"""Real localhost authenticated SSE integration on fresh SQLite; no Gemini or real orders."""
import asyncio
import json
import os
import socket
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from verify_ai_commerce_live import require, original_fingerprints, seed_fixture,evaluation_customer,check_integrity

async def read_event(lines):
    name=None;data=[]
    async for line in lines:
        if line.startswith("event: "):name=line[7:]
        elif line.startswith("data: "):data.append(line[6:])
        elif not line and name:return name,json.loads("\n".join(data))
    raise RuntimeError("SSE connection closed")

async def journey(base):
    import httpx
    from app.security import create_access_token
    from app.order_service import place_order,preview_order
    from app.cart_service import add_to_cart
    from app.order_tracking import track_order,advance_due_orders
    user=await evaluation_customer(base,500)
    other=await evaluation_customer(base,500)
    headers={"Authorization":"Bearer "+create_access_token(user)}
    other_headers={"Authorization":"Bearer "+create_access_token(other)}
    async with httpx.AsyncClient(base_url=base,timeout=25,trust_env=False,follow_redirects=False) as client:
        denied=await client.get("/orders/live/stream")
        require(denied.status_code==401,"Unauthenticated SSE was not denied")
        print("PASS: Anonymous requests rejected")
        async with client.stream("GET","/orders/live/stream",headers=headers) as response:
            require(response.status_code==200 and response.headers["content-type"].startswith("text/event-stream"),"Missing SSE response")
            require("no-store" in response.headers["cache-control"],"Private SSE caching not disabled")
            lines=response.aiter_lines()
            name,data=await asyncio.wait_for(read_event(lines),10)
            require(name=="orders" and data["user_id"]==user and not data["orders"],"Unexpected initial snapshot")
            add_to_cart(user,"D1",1)
            oid=place_order(user,preview_order(user)["confirmation_id"],True)["order_id"]
            name,data=await asyncio.wait_for(read_event(lines),10)
            require(name=="orders" and data["orders"][0]["order_id"]==oid and data["orders"][0]["status"]=="PLACED","New order not pushed")
            print("PASS: Newly placed simulated order pushed without refresh")
            async with client.stream("GET","/orders/live/stream",headers=other_headers) as second:
                name,isolated=await asyncio.wait_for(read_event(second.aiter_lines()),10)
                require(name=="orders" and isolated["user_id"]==other and not isolated["orders"],"Other customer's data leaked")
            print("PASS: Authenticated account isolation")
            # The running simulator itself advances the accepted step.
            while True:
                name,data=await asyncio.wait_for(read_event(lines),15)
                if name=="orders" and data["orders"][0]["status"]=="ACCEPTED":break
            print("PASS: Background simulator automatically pushed ACCEPTED")
            # Advance the same real simulator using its synthetic clock to avoid
            # waiting through the entire simulated preparation/delivery duration.
            schedule=track_order(user,oid)["simulation_schedule"]
            for status in ("PREPARING","OUT_FOR_DELIVERY","DELIVERED"):
                advance_due_orders(now=schedule[status])
                while True:
                    name,data=await asyncio.wait_for(read_event(lines),10)
                    if name=="orders" and data["orders"][0]["status"]==status:break
                require(set(data["orders"][0])=={"order_id","status","history"},"Unexpected private fields")
                print("PASS: Pushed "+status+" on the existing connection")
            require(data["active_count"]==0 and len(data["orders"][0]["history"])==5,"Invalid final timeline")
        async with client.stream("GET","/orders/live/stream",headers=headers) as reconnect:
            name,replayed=await asyncio.wait_for(read_event(reconnect.aiter_lines()),10)
            require(name=="orders" and replayed==data,"Reconnect failed to reconstruct persisted status")
        print("PASS: Reconnect restores persisted delivered timeline")
    check_integrity()

def main():
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    listener.bind(("127.0.0.1",0));listener.listen(128)
    port=listener.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    os.environ["TWIGGY_PUBLIC_BASE_URL"]=base
    os.environ["MCP_PUBLIC_BASE_URL"]=base
    from app import database
    original=Path(database.DB_PATH).resolve()
    baseline=original_fingerprints(original)
    try:
        with TemporaryDirectory(prefix="twiggy_g3_") as tmp:
            database.DB_PATH=Path(tmp)/"isolated.db"
            require(database.DB_PATH.resolve()!=original,"Database isolation failed")
            server=thread=None
            try:
                seed_fixture(database)
                from app.api import app
                import uvicorn
                server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,lifespan="on",log_level="warning"))
                thread=threading.Thread(target=server.run,kwargs={"sockets":[listener]},daemon=True)
                thread.start();deadline=time.monotonic()+20
                while not server.started and thread.is_alive() and time.monotonic()<deadline:time.sleep(.05)
                require(server.started,"Temporary server failed to start")
                asyncio.run(asyncio.wait_for(journey(base),timeout=100))
            finally:
                if server is not None:server.should_exit=True
                if thread is not None:
                    thread.join(timeout=20);require(not thread.is_alive(),"Temporary server did not stop")
                database.DB_PATH=original
    finally:
        listener.close()
        require(original_fingerprints(original)==baseline,"Original database or sidecars changed")
        print("PASS: Original database and sidecars unchanged")
    print("G3 LIVE ORDER STATUS STREAM VERIFICATION PASSED")

if __name__=="__main__":main()
