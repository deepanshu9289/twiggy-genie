"""Live loopback MCP acceptance of one verified recommendation; no LLM or real order."""
import asyncio
import os

NATURAL = os.getenv("TWIGGY_NATURAL_LANGUAGE_TEST") == "1"
from pathlib import Path
from tempfile import TemporaryDirectory
import socket
import threading
import time
from uuid import uuid4

from verify_ai_commerce_live import original_fingerprints, require, evaluation_customer, rows, scalar


async def journey(base):
    from app.agent_cart_planning import run_commerce_agent
    from app.agent_mcp_client import open_agent_mcp_session, execute_conversation_tool
    from app.cart_service import view_cart
    from app.conversation_service import create_conversation, begin_turn, complete_turn
    uid=await evaluation_customer(base,500)
    cid=create_conversation(uid,"Affirmative recommendation verification")["id"]
    endpoint=base+"/mcp"
    first=begin_turn(uid,cid,"Show chole bhature options",str(uuid4()))["turn"]
    async with open_agent_mcp_session(uid,endpoint=endpoint) as client:
        result=await execute_conversation_tool(client,uid,cid,first["id"],"get_menu",
                                             {"restaurant_id":"R033","query":"Chole Bhature (Regular)"})
    require(any(d["dish_id"]=="D0811" and d["price"]==184 for d in result["restaurant"]["dishes"]),
            "Original catalog dish unavailable")
    complete_turn(uid,cid,first["id"],"Here is the retrieved menu.","gemini","deterministic-regression")
    details=begin_turn(uid,cid,"Tell me about D0811",str(uuid4()))["turn"]
    displayed=("Here are the details for **Chole Bhature (Regular)** (Dish ID: **D0811**) from "
               "**Tadka Express 33**: Price ₹184, allergens: gluten. No order has been placed. "
               "Let me know if you would like to add this to your cart!")
    complete_turn(uid,cid,details["id"],displayed,"gemini","deterministic-regression")
    before=view_cart(uid)
    async def yes(message="yes"):
        t=begin_turn(uid,cid,message,str(uuid4()))["turn"]
        result=await run_commerce_agent(uid,cid,t["id"],[],endpoint=endpoint)
        complete_turn(uid,cid,t["id"],result.assistant_text,"gemini","deterministic-regression")
        return t["id"],result.assistant_text
    turn,text=await yes("yess" if NATURAL else "yes")
    require("Add 1" in text and "D0811" in text and "Rs. 184" in text,"First yes did not create correct proposal")
    require(view_cart(uid)==before,"First yes mutated cart")
    approvals=rows("SELECT cart_revision,state FROM agent_action_approvals WHERE proposal_turn_id=?",(turn,))
    require(len(approvals)==1 and approvals[0]["state"]=="PENDING" and approvals[0]["cart_revision"]==before["revision"],
            "Missing revision-bound approval")
    print("PASS: first yes proposed D0811, one unit, Rs. 184; no mutation",flush=True)
    _,text=await yes("yes, add it" if NATURAL else "yes")
    require("Cart updated successfully" in text,"Second yes did not approve")
    cart=view_cart(uid)
    require(cart["total_quantity"]==1 and cart["subtotal"]==184 and cart["items"][0]["dish_id"]=="D0811","Wrong cart")
    print("PASS: second yes added exactly one D0811",flush=True)
    _,text=await yes()
    require("no current proposal" in text.lower() and view_cart(uid)==cart,"Duplicate approval was replayed")
    require(scalar("SELECT COUNT(*) FROM orders WHERE user_id=?",(uid,))==0,"Unexpected order")
    require(scalar("PRAGMA integrity_check")=="ok" and not rows("PRAGMA foreign_key_check"),"DB integrity failure")
    print("PASS: third yes did not duplicate; no order placed; database integrity verified",flush=True)


def main():
    import uvicorn
    import app.database as database
    from seed_database import seed_database
    original=Path(database.DB_PATH).resolve()
    baseline=original_fingerprints(original)
    with TemporaryDirectory(prefix="twiggy_affirmative_selection_") as folder:
        database.DB_PATH=Path(folder)/"isolated.db"
        try:
            seed_database()
            from app.api import app
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
                listener.bind(("127.0.0.1",0)); listener.listen(128)
                port=listener.getsockname()[1]
                server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,lifespan="on",log_level="warning"))
                thread=threading.Thread(target=server.run,kwargs={"sockets":[listener]},daemon=True)
                thread.start()
                try:
                    deadline=time.monotonic()+20
                    while not server.started and thread.is_alive() and time.monotonic()<deadline:
                        time.sleep(.05)
                    require(server.started,"MCP server failed to start")
                    asyncio.run(asyncio.wait_for(journey(f"http://127.0.0.1:{port}"),timeout=120))
                finally:
                    server.should_exit=True
                    thread.join(20)
                    require(not thread.is_alive(),"MCP server failed to stop")
        finally:
            database.DB_PATH=original
            require(original_fingerprints(original)==baseline,"Original database changed")
    print("ALL AFFIRMATIVE SELECTION CHECKS PASSED",flush=True)

if __name__=="__main__":
    main()
