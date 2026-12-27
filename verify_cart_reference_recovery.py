"""Real MCP + original competition catalog regression; no LLM or external orders."""
import asyncio
import os

NATURAL = os.getenv("TWIGGY_NATURAL_LANGUAGE_TEST") == "1"
from pathlib import Path
from tempfile import TemporaryDirectory
import socket
import threading
import time
from uuid import uuid4

from verify_ai_commerce_live import (
    original_fingerprints, require, evaluation_customer, rows, scalar
)


async def journey(base):
    from app.agent_cart_planning import CartProposalPlanner, run_commerce_agent
    from app.agent_mcp_client import open_agent_mcp_session
    from app.cart_service import view_cart, add_to_cart, remove_from_cart
    from app.conversation_service import create_conversation, begin_turn, complete_turn

    uid = await evaluation_customer(base, 500)
    cid = create_conversation(uid, "Cart reference recovery regression")["id"]
    endpoint = base + "/mcp"

    async def propose():
        turn = begin_turn(uid, cid, ("plese ad one dish D0218 to my crt" if NATURAL else "Add one dish D0218 to my cart"), str(uuid4()))["turn"]
        before = view_cart(uid)
        async with open_agent_mcp_session(uid, endpoint=endpoint) as client:
            text, calls = await CartProposalPlanner({}).propose(
                client, uid, cid, turn["id"], "add_to_cart", {"dish_id":"D0218","quantity":1}
            )
        require(calls == 2 and "Kadai Paneer (Regular)" in text and "Rs. 409" in text,
                "Exact dish recovery failed")
        require(view_cart(uid) == before, "Proposal mutated cart")
        approval = rows("SELECT cart_revision,state FROM agent_action_approvals WHERE proposal_turn_id=?",(turn["id"],))
        require(len(approval)==1 and approval[0]["state"]=="PENDING" and approval[0]["cart_revision"]==before["revision"],
                "Approval not bound to exact snapshot")
        complete_turn(uid,cid,turn["id"],text,"gemini","deterministic-regression")
        return before

    async def approve():
        turn = begin_turn(uid,cid,"yes, add it" if NATURAL else "yes",str(uuid4()))["turn"]
        result = await run_commerce_agent(uid,cid,turn["id"],[],endpoint=endpoint)
        complete_turn(uid,cid,turn["id"],result.assistant_text,"gemini","deterministic-regression")
        return result.assistant_text

    # Reproduce the user's real revision 0 -> 2, empty-cart situation.
    before = await propose()
    add_to_cart(uid,"D0218",1,expected_revision=before["revision"])
    remove_from_cart(uid,"D0218",expected_revision=before["revision"]+1)
    require(view_cart(uid)["revision"]==before["revision"]+2,"Unexpected revision")
    require("Your cart changed after the proposal" in await approve(),"Stale approval was not rejected")
    require(view_cart(uid)["total_quantity"]==0,"Stale approval altered cart")
    print("PASS: stale empty cart revision rejected (0 -> 2)",flush=True)

    await propose()
    require("Cart updated successfully" in await approve(),"Fresh verified approval failed")
    cart = view_cart(uid)
    require(cart["total_quantity"]==1 and cart["subtotal"]==409 and cart["items"][0]["dish_id"]=="D0218",
            "Wrong final cart")
    require(scalar("SELECT COUNT(*) FROM orders WHERE user_id=?",(uid,))==0,"Unexpected order")
    print("PASS: D0218 recovered through actual MCP, explicitly approved, added once (Rs. 409)",flush=True)
    require(scalar("PRAGMA integrity_check")=="ok" and not rows("PRAGMA foreign_key_check"),"Database integrity failed")


def main():
    import uvicorn
    import app.database as database
    from seed_database import seed_database
    original = Path(database.DB_PATH).resolve()
    baseline = original_fingerprints(original)
    with TemporaryDirectory(prefix="twiggy_cart_recovery_") as folder:
        database.DB_PATH = Path(folder) / "isolated.db"
        server = thread = None
        try:
            seed_database()
            from app.api import app
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as listener:
                listener.bind(("127.0.0.1",0))
                listener.listen(128)
                port = listener.getsockname()[1]
                server = uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,
                                        lifespan="on",log_level="warning"))
                thread = threading.Thread(target=server.run,kwargs={"sockets":[listener]},daemon=True)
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
    print("ALL CART REFERENCE RECOVERY CHECKS PASSED",flush=True)

if __name__ == "__main__":
    main()
