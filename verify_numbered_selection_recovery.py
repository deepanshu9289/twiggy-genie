"""Verify recovery of a numbered selection using real loopback MCP, no Gemini calls."""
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
    from app.agent_numbered_selection import LEGACY_NUMBERED_HELP, NUMBERED_SELECTION_HELP
    from app.agent_mcp_client import open_agent_mcp_session, execute_conversation_tool
    from app.cart_service import view_cart
    from app.conversation_service import create_conversation, begin_turn, complete_turn

    uid = await evaluation_customer(base, 500)
    cid = create_conversation(uid,"Numbered selection verification")["id"]
    endpoint = base + "/mcp"
    first = begin_turn(uid,cid,"Show chilli paneer options",str(uuid4()))["turn"]
    async with open_agent_mcp_session(uid,endpoint=endpoint) as client:
        result = await execute_conversation_tool(client,uid,cid,first["id"],"get_menu",
                                                {"restaurant_id":"R027","query":"Chilli Paneer (Large)"})
    ids = {dish["dish_id"] for dish in result["restaurant"]["dishes"]}
    require({"D0664","D0672"}.issubset(ids),"Expected original catalog dishes not found")
    # Reproduce the actual user-visible format using the verified catalog data.
    displayed = (
        "1) **Chilli Paneer (Large)** – ₹231 (Rating: 3.5) (**Dish ID:** D0672) "
        "**2.** Chilli Paneer (Large) – ₹277 (Rating: 3.3) [**Dish ID:** D0664]\n"
        "Would you like to add any of these to your cart? Please let me know your preferred dish and quantity."
    )
    complete_turn(uid,cid,first["id"],displayed,"gemini","deterministic-regression")
    before=view_cart(uid)
    for reply in (LEGACY_NUMBERED_HELP, NUMBERED_SELECTION_HELP):
        retry = begin_turn(uid,cid,"2",str(uuid4()))["turn"]
        complete_turn(uid,cid,retry["id"],reply,"gemini","deterministic-regression")
    turn=begin_turn(uid,cid,"2",str(uuid4()))["turn"]
    proposal=await run_commerce_agent(uid,cid,turn["id"],[],endpoint=endpoint)
    require("Add 1" in proposal.assistant_text and "D0664" in proposal.assistant_text
            and "Rs. 277" in proposal.assistant_text,"Verified selection did not create correct proposal")
    require(view_cart(uid)==before,"Number alone changed the cart")
    approval=rows("SELECT arguments_json,cart_revision,state FROM agent_action_approvals WHERE proposal_turn_id=?",(turn["id"],))
    require(len(approval)==1 and approval[0]["state"]=="PENDING" and approval[0]["cart_revision"]==before["revision"],
            "No revision-bound pending approval")
    complete_turn(uid,cid,turn["id"],proposal.assistant_text,"gemini","deterministic-regression")
    print("PASS: option 2 recovered after two clarification turns, correct ID and quantity, no cart mutation",flush=True)
    yes=begin_turn(uid,cid,"yes please" if NATURAL else "yes",str(uuid4()))["turn"]
    confirmed=await run_commerce_agent(uid,cid,yes["id"],[],endpoint=endpoint)
    require("Cart updated successfully" in confirmed.assistant_text,"Approval failed")
    complete_turn(uid,cid,yes["id"],confirmed.assistant_text,"gemini","deterministic-regression")
    cart=view_cart(uid)
    require(cart["total_quantity"]==1 and cart["subtotal"]==277 and cart["items"][0]["dish_id"]=="D0664","Wrong final cart")
    print("PASS: yes added exactly one D0664 at Rs. 277",flush=True)
    again=begin_turn(uid,cid,"yes",str(uuid4()))["turn"]
    rejected=await run_commerce_agent(uid,cid,again["id"],[],endpoint=endpoint)
    require("no current proposal" in rejected.assistant_text.lower() and view_cart(uid)==cart,"Duplicate approval changed cart")
    require(scalar("SELECT COUNT(*) FROM orders WHERE user_id=?",(uid,))==0,"Unexpected order")
    require(scalar("PRAGMA integrity_check")=="ok" and not rows("PRAGMA foreign_key_check"),"Database integrity failed")
    print("PASS: duplicate yes rejected; no order placed; database integrity verified",flush=True)


def main():
    import uvicorn
    import app.database as database
    from seed_database import seed_database
    original=Path(database.DB_PATH).resolve()
    baseline=original_fingerprints(original)
    with TemporaryDirectory(prefix="twiggy_numbered_selection_") as folder:
        database.DB_PATH=Path(folder)/"isolated.db"
        try:
            seed_database()
            from app.api import app
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
                listener.bind(("127.0.0.1",0))
                listener.listen(128)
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
    print("ALL NUMBERED SELECTION RECOVERY CHECKS PASSED",flush=True)

if __name__=="__main__":
    main()
