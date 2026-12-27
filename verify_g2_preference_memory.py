"""Verify real authenticated MCP preference memory on a fresh loopback SQLite fixture.
No external model requests, real customer data, real food orders or billing.
"""
import asyncio
import os
import socket
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from verify_ai_commerce_live import (require, original_fingerprints, seed_fixture,
    evaluation_customer, Journey, events_of, assert_no_mutation, approval_for,
    cart_quantity, order_count, check_integrity)

async def journey(base):
    from app.cart_service import add_to_cart
    from app.order_service import preview_order, place_order
    from app.order_tracking import track_order
    from app.transaction_manager import database_transaction
    from app.gemini_provider import GeminiProvider
    user = await evaluation_customer(base, 500)
    other = await evaluation_customer(base, 500)
    for _ in range(2):
        add_to_cart(user,"D1",1)
        placed=place_order(user,preview_order(user)["confirmation_id"],True)
        tracked=track_order(user,placed["order_id"])
        with patch("app.order_tracking.time.time",return_value=tracked["simulation_schedule"]["DELIVERED"]):
            track_order(user,placed["order_id"])
    with database_transaction(write=True) as conn:
        conn.execute("UPDATE dishes SET price=130 WHERE id='D1'")
    a=Journey(user,base+"/mcp","Preference memory")
    b=Journey(other,base+"/mcp","Isolated preference memory")
    # Deterministic feature: fail the test if any model call is attempted.
    with patch.object(GeminiProvider,"generate",side_effect=AssertionError("Unexpected model call")):
        recalled=await a.send("My usual from Verification Kitchen?","Delivered-history recommendation")
        require("D1" in recalled["turn"]["assistant_text"] and "Rs. 130" in recalled["turn"]["assistant_text"]
                and "2 delivered orders" in recalled["turn"]["assistant_text"],"Usual dish or current price mismatch")
        require(len(events_of(recalled,"get_order_history"))==1 and len(events_of(recalled,"get_menu"))==1,"Missing real MCP evidence")
        assert_no_mutation(recalled)
        require(cart_quantity(user)==0 and order_count(user)==2,"Recommendation changed commerce state")
        proposed=await a.send("yes","Selection creates approval")
        approval_for(proposed,"add_to_cart",{"dish_id":"D1","quantity":1})
        assert_no_mutation(proposed)
        require(cart_quantity(user)==0,"Selection mutated cart")
        approved=await a.send("yes","Explicit approval adds one unit")
        require(len(events_of(approved,"add_to_cart"))==1 and cart_quantity(user)==1 and order_count(user)==2,
                "Approval did not add exactly one unit")
        isolated=await b.send("my usual","Independent customer without history")
        require("D1" not in isolated["turn"]["assistant_text"] and "Paneer Rice" not in isolated["turn"]["assistant_text"],
                "Other customer's order data leaked")
        assert_no_mutation(isolated)
    check_integrity()

def main():
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    listener.bind(("127.0.0.1",0))
    listener.listen(128)
    port=listener.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    # These settings affect only this test process; no configured API key is used.
    os.environ["TWIGGY_PUBLIC_BASE_URL"]=base
    os.environ["MCP_PUBLIC_BASE_URL"]=base
    os.environ["GEMINI_API_KEY"]="synthetic-test-only-not-a-provider-key"
    from app import database
    original=Path(database.DB_PATH).resolve()
    baseline=original_fingerprints(original)
    try:
        with TemporaryDirectory(prefix="twiggy_g2_") as tmp:
            database.DB_PATH=Path(tmp)/"fixture.db"
            require(database.DB_PATH.resolve()!=original,"Database isolation failed")
            server=thread=None
            try:
                seed_fixture(database)
                from app.api import app
                import uvicorn
                server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,
                    lifespan="on",log_level="warning",access_log=False))
                thread=threading.Thread(target=server.run,kwargs={"sockets":[listener]},daemon=True)
                thread.start()
                deadline=time.monotonic()+20
                while not server.started and thread.is_alive() and time.monotonic()<deadline:
                    time.sleep(.05)
                require(server.started,"Temporary MCP server failed to start")
                asyncio.run(asyncio.wait_for(journey(base),timeout=120))
            finally:
                if server is not None:
                    server.should_exit=True
                if thread is not None:
                    thread.join(timeout=20)
                    require(not thread.is_alive(),"Temporary MCP server did not stop")
                database.DB_PATH=original
    finally:
        listener.close()
        require(original_fingerprints(original)==baseline,"Original database or sidecar changed")
        print("PASS: Original database and sidecars unchanged")
    print("G2 PREFERENCE MEMORY LIVE MCP VERIFICATION PASSED")

if __name__=="__main__":
    main()
