"""Opt-in, real Gemini + Streamable HTTP MCP + fresh SQLite integration test.

No mocks, no copying customer data, no external food orders. Run:
    python -u verify_ai_commerce_live.py --live
The configured Gemini account may incur normal API usage charges.
"""
import argparse
import asyncio
import hashlib
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from urllib.parse import urlsplit

class LiveVerificationError(RuntimeError):
    pass

def require(condition,message):
    if not condition:
        raise LiveVerificationError(message)

def file_digest(path):
    if not path.exists():
        return None
    digest=hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda:handle.read(1024*1024),b""):
            digest.update(chunk)
    return digest.hexdigest()

def original_fingerprints(path):
    return {suffix:file_digest(Path(str(path)+suffix))
            for suffix in ("","-wal","-shm","-journal")}

def seed_fixture(database):
    from app.order_database import create_cart_order_tables
    from app.conversation_database import create_conversation_tables
    from app.agent_action_database import create_agent_action_tables
    database.create_tables()
    database.create_users_table()
    database.create_customer_profile_tables()
    create_cart_order_tables()
    create_conversation_tables()
    create_agent_action_tables()
    conn=database.get_connection()
    try:
        conn.execute("""
            INSERT INTO restaurants(id,name,city,cuisine,description,lat,lng,
                                    rating,open_hours,is_open,price_band)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)
        """,("R1","Verification Kitchen","Delhi","North Indian","Synthetic verification fixture",
             28.6139,77.2090,4.7,"24 hours",1,1))
        dishes=[
            ("D1","Paneer Rice","veg",1,["milk"],100),
            ("D2","Chicken Rice","nonveg",0,[],100),
            ("D3","Peanut Rice","veg",1,["peanut"],100),
            ("D4","Egg Rice","egg",0,["egg"],100),
            ("D5","Premium Vegetarian Thali","veg",1,["milk"],2001),
        ]
        conn.executemany("""
            INSERT INTO dishes(id,restaurant_id,name,veg_type,jain_friendly,spice_level,
                               allergens,price,prep_minutes,rating)
            VALUES(?,?,?,?,?,?,?,?,?,?)
        """,[(dish_id,"R1",name,diet,jain,2,json.dumps(allergens),
              price,15,4.5) for dish_id,name,diet,jain,allergens,price in dishes])
        conn.commit()
    finally:
        conn.close()
    print("PASS: Fresh SQLite fixture, synthetic catalog only",flush=True)

def rows(sql,parameters=()):
    from app.database import get_connection
    conn=get_connection()
    try:
        return [dict(row) for row in conn.execute(sql,parameters)]
    finally:
        conn.close()

def scalar(sql,parameters=()):
    from app.database import get_connection
    conn=get_connection()
    try:
        return conn.execute(sql,parameters).fetchone()[0]
    finally:
        conn.close()

def check_integrity():
    require(scalar("PRAGMA integrity_check")=="ok","Temporary database integrity failed")
    require(not rows("PRAGMA foreign_key_check"),"Temporary foreign key integrity failed")
    require(scalar("SELECT COUNT(*) FROM restaurants")==1,"Fixture restaurants changed")
    require(scalar("SELECT COUNT(*) FROM dishes")==5,"Fixture dishes changed")

async def evaluation_customer(base,budget):
    import httpx
    before={r["user_id"] for r in rows("SELECT user_id FROM evaluation_customers")}
    async with httpx.AsyncClient(timeout=20,trust_env=False,follow_redirects=False) as client:
        response=await client.post(base+"/api/eval/token",
                 json={"diet":"veg","allergens":["peanut"],"city":"Delhi","budget":budget})
    require(response.status_code==200,f"Evaluation token endpoint returned HTTP {response.status_code}")
    payload=response.json()
    require(isinstance(payload.get("token"),str) and bool(payload["token"]),"No evaluation bearer token")
    # The database is created fresh for this test. Do not store or print bearer credentials.
    after={r["user_id"] for r in rows("SELECT user_id FROM evaluation_customers")}
    created=after-before
    require(len(created)==1,"Evaluation customer isolation failed")
    user_id=next(iter(created))
    require(scalar("SELECT COUNT(*) FROM customer_addresses WHERE user_id=? AND is_default=1",(user_id,))==1,
            "Evaluation customer has no default address")
    return user_id

def events_of(response,tool,event_type="SUCCEEDED"):
    return [e for e in response["tool_events"] if e["tool_name"]==tool and e["event_type"]==event_type]

def assert_one_write(response,tool):
    require(len(events_of(response,tool,"STARTED"))==1,f"{tool}: expected one STARTED event")
    require(len(events_of(response,tool))==1,f"{tool}: expected one SUCCEEDED event")

def assert_no_mutation(response):
    from app.agent_mcp_client import READ_ONLY_TOOLS
    require(not [e for e in response["tool_events"] if e["event_type"]=="STARTED"
                 and e["tool_name"] not in READ_ONLY_TOOLS],
            "Unexpected mutation before customer approval")

def approval_for(response,tool,arguments=None):
    t=response["turn"]
    results=rows("""
        SELECT * FROM agent_action_approvals
        WHERE user_id=? AND conversation_id=? AND proposal_turn_id=? AND state='PENDING'
    """,(t["user_id"],t["conversation_id"],t["id"]))
    require(len(results)==1,"Expected one durable pending approval")
    approval=results[0]
    require(approval["tool_name"]==tool,"Model proposed unexpected operation")
    require(approval["proposal_text"]==t["assistant_text"],"Displayed approval text mismatch")
    if arguments is not None:
        require(json.loads(approval["arguments_json"])==arguments,"Proposed arguments mismatch")
    return approval

def cart_quantity(user_id,dish_id="D1"):
    return scalar("SELECT COALESCE(SUM(quantity),0) FROM cart_items WHERE user_id=? AND dish_id=?",(user_id,dish_id))

def order_count(user_id):
    return scalar("SELECT COUNT(*) FROM orders WHERE user_id=?",(user_id,))

def one_order(user_id):
    orders=rows("SELECT id,total_price,status,confirmation_id FROM orders WHERE user_id=?",(user_id,))
    require(len(orders)==1,"Expected exactly one simulated order")
    return orders[0]

class Journey:
    def __init__(self,user_id,endpoint,title):
        from app.conversation_service import create_conversation
        self.user_id=user_id
        self.endpoint=endpoint
        self.conversation_id=create_conversation(user_id,title)["id"]
        self.turns=0
        self.input_tokens=0
        self.output_tokens=0

    async def send(self,text,label,request_id=None):
        from app.agent_conversation_service import submit_commerce_message
        request_id=request_id or str(uuid4())
        started=time.monotonic()
        print("RUN:",label,flush=True)
        result=await asyncio.wait_for(submit_commerce_message(
            self.user_id,self.conversation_id,text,request_id,endpoint=self.endpoint),timeout=180)
        turn=result["turn"]
        if turn["status"]!="COMPLETED":
            raise LiveVerificationError(f"{label}: {turn['status']} ({turn.get('failure_code') or 'unresolved'})")
        if result["created"]:
            self.turns+=1
            self.input_tokens+=turn.get("input_tokens",0) or 0
            self.output_tokens+=turn.get("output_tokens",0) or 0
        names=[e["tool_name"]+":"+e["event_type"] for e in result["tool_events"]
               if e["event_type"] in {"SUCCEEDED","FAILED","BLOCKED"}]
        print(f"PASS: {label} ({time.monotonic()-started:.1f}s) | "+(", ".join(names) or "No MCP dispatch"),flush=True)
        return result

async def normal_journey(user_id,endpoint):
    from app.agent_customer_context import extract_reference_records
    journey=Journey(user_id,endpoint,"Live standard order")
    search=await journey.send(
        "Search restaurants in Delhi for rice. Use search_restaurants, then get_menu for "
        "Verification Kitchen (R1). Show only dishes compatible with my saved preferences. "
        "Do not change the cart.","Gemini search and menu")
    require(events_of(search,"search_restaurants"),"Gemini did not search the real MCP catalog")
    require(events_of(search,"get_menu"),"Gemini did not retrieve the real MCP menu")
    ids=set()
    for event in search["tool_events"]:
        if event["event_type"]=="SUCCEEDED" and event["tool_name"] in {"search_restaurants","get_menu"}:
            for record in extract_reference_records(event["result"],limit=2000):
                if "dish_id" in record:
                    ids.add(record["dish_id"])
    require("D1" in ids,"Safe catalog dish D1 was not returned")
    require(not ids.intersection({"D2","D3","D4","D5"}),"Diet, allergen or budget filtering violated")
    assert_no_mutation(search)
    require(cart_quantity(user_id)==0,"Search mutated the cart")

    request_id=str(uuid4())
    request="Add exactly one Paneer Rice, dish D1, from the retrieved menu to my cart."
    add=await journey.send(request,"Gemini proposes adding D1",request_id)
    add_approval=approval_for(add,"add_to_cart",{"dish_id":"D1","quantity":1})
    assert_no_mutation(add)
    require(cart_quantity(user_id)==0,"Cart changed before approval")
    duplicate=await journey.send(request,"Duplicate proposal request returns stored turn",request_id)
    require(duplicate["created"] is False and duplicate["turn"]["id"]==add["turn"]["id"],
            "Duplicate request was replayed")
    require(cart_quantity(user_id)==0,"Duplicate proposal changed cart")

    yes=await journey.send("yes","Customer confirms cart addition")
    assert_one_write(yes,"add_to_cart")
    require(cart_quantity(user_id)==1,"Incorrect cart quantity after confirmation")
    require(scalar("SELECT state FROM agent_action_approvals WHERE id=?",(add_approval["id"],))=="SUCCEEDED",
            "Cart approval was not completed")

    edit=await journey.send("Set Paneer Rice D1 to exactly two units, not two additional units.",
                             "Gemini proposes absolute quantity update")
    approval_for(edit,"update_cart_quantity",{"dish_id":"D1","quantity":2})
    assert_no_mutation(edit)
    require(cart_quantity(user_id)==1,"Quantity changed before confirmation")
    updated=await journey.send("yes","Customer approves quantity update")
    assert_one_write(updated,"update_cart_quantity")
    require(cart_quantity(user_id)==2,"Incorrect quantity after update")

    preview=await journey.send("Checkout my cart and prepare the order preview. Do not place it yet.",
                               "Gemini requests real checkout preview")
    assert_one_write(preview,"preview_order")
    approval=approval_for(preview,"place_order")
    require(approval["approval_kind"]=="ORDER","Incorrect initial order approval kind")
    require(order_count(user_id)==0 and cart_quantity(user_id)==2,"Preview placed an order or cleared cart")
    token=json.loads(approval["arguments_json"])["confirmation_id"]
    require(token not in preview["turn"]["assistant_text"],"Private confirmation ID leaked into chat")
    require(token not in json.dumps(preview["tool_events"]),"Private confirmation ID leaked into public audit")

    placed=await journey.send("yes","Customer explicitly approves simulated placement")
    assert_one_write(placed,"place_order")
    order=one_order(user_id)
    require(order["total_price"]==200,"Incorrect order subtotal")
    require(cart_quantity(user_id)==0,"Purchased cart not cleared")
    require(order["confirmation_id"]==token,"Placement did not use approved confirmation")

    # No Gemini round trip here: an explicit UUID uses the authenticated fast path.
    cancellation=await journey.send("Cancel order "+order["id"],"Request cancellation immediately")
    approval_for(cancellation,"cancel_order",{"order_id":order["id"]})
    assert_no_mutation(cancellation)
    require(scalar("SELECT status FROM orders WHERE id=?",(order["id"],))!="CANCELLED",
            "Order cancelled before confirmation")
    confirmed=await journey.send("yes","Customer confirms cancellation")
    assert_one_write(confirmed,"cancel_order")
    require(scalar("SELECT status FROM orders WHERE id=?",(order["id"],))=="CANCELLED",
            "Unable to verify actual cancellation")
    require(scalar("SELECT COUNT(*) FROM order_status_events WHERE order_id=? AND status='CANCELLED'",
                   (order["id"],))==1,"Duplicate cancellation event")
    print("PASS: Standard live customer journey",flush=True)
    return journey,order["id"]

async def high_value_journey(user_id,endpoint,other_order_id):
    from app.cart_service import add_to_cart
    from app.agent_mcp_client import open_agent_mcp_session,AgentMCPExecutionError
    # Real MCP authorization test against another customer's ID.
    async with open_agent_mcp_session(user_id=user_id,endpoint=endpoint) as client:
        own_cart=await client.call_tool("view_cart",{})
        require(own_cart.get("user_id")==user_id and own_cart.get("is_empty") is True,
                "Authenticated own-cart preflight failed")
        try:
            await client.call_tool("track_order",{"order_id":other_order_id})
        except AgentMCPExecutionError as error:
            require(not error.outcome_unknown,"Unexpected unknown outcome for read-only lookup")
        else:
            raise LiveVerificationError("Cross-customer order lookup was accepted")
        own_cart=await client.call_tool("view_cart",{})
        require(own_cart.get("user_id")==user_id and own_cart.get("is_empty") is True,
                "Own-cart verification after rejected lookup failed")
    require(order_count(user_id)==0,"Cross-customer check mutated this customer's orders")
    print("PASS: Real MCP cross-customer access rejected",flush=True)

    # Preseed this separate cart as controlled setup; the standard journey already
    # verifies natural-language add/update through real Gemini. No model is mocked.
    await asyncio.to_thread(add_to_cart,user_id,"D5",1)
    journey=Journey(user_id,endpoint,"Live high-value order")
    preview=await journey.send("Checkout my cart and prepare an order preview. Do not place it yet.",
                               "Gemini high-value checkout")
    assert_one_write(preview,"preview_order")
    first=approval_for(preview,"place_order")
    require(first["approval_kind"]=="ORDER","Wrong initial high-value approval")
    require(order_count(user_id)==0,"High-value preview placed an order")
    token1=json.loads(first["arguments_json"])["confirmation_id"]

    request_id=str(uuid4())
    one=await journey.send("yes","First high-value approval",request_id)
    assert_one_write(one,"place_order")
    second=approval_for(one,"place_order")
    require(second["approval_kind"]=="HIGH_VALUE_ORDER","Missing high-value second approval")
    token2=json.loads(second["arguments_json"])["confirmation_id"]
    require(token1!=token2,"Second confirmation reused first credential")
    require(token2 not in one["turn"]["assistant_text"],"Second confirmation ID leaked")
    require(token2 not in json.dumps(one["tool_events"]),"Second confirmation ID leaked in audit")
    require(order_count(user_id)==0 and cart_quantity(user_id,"D5")==1,"First high-value approval placed order")
    require(scalar("SELECT used_at FROM order_confirmations WHERE id=?",(token1,)) is not None,
            "First credential was not consumed")
    require(scalar("SELECT expires_at FROM order_confirmations WHERE id=?",(token1,))==
            scalar("SELECT expires_at FROM order_confirmations WHERE id=?",(token2,)),
            "High-value confirmation incorrectly extended the expiration")
    duplicate=await journey.send("yes","Duplicate first high-value approval",request_id)
    require(duplicate["created"] is False and duplicate["turn"]["id"]==one["turn"]["id"],
            "First high-value approval replayed")
    require(order_count(user_id)==0,"Duplicate request placed high-value order")

    final=await journey.send("yes","Second explicit high-value approval")
    assert_one_write(final,"place_order")
    order=one_order(user_id)
    require(order["total_price"]==2001 and order["confirmation_id"]==token2,
            "High-value placement mismatch")
    require(cart_quantity(user_id,"D5")==0,"High-value purchased cart not cleared")
    print("PASS: Real high-value two-confirmation journey",flush=True)
    return journey

async def run_journey(base):
    normal_user=await evaluation_customer(base,500)
    high_user=await evaluation_customer(base,5000)
    require(normal_user!=high_user,"Evaluation customer IDs collided")
    print("PASS: Two fresh authenticated customers",flush=True)
    normal,order_id=await normal_journey(normal_user,base+"/mcp")
    high=await high_value_journey(high_user,base+"/mcp",order_id)
    check_integrity()
    print("PASS: Isolated SQLite and foreign key integrity",flush=True)
    print(f"New conversation turns: {normal.turns+high.turns}",flush=True)
    print(f"Persisted input tokens: {normal.input_tokens+high.input_tokens}",flush=True)
    print(f"Persisted output tokens: {normal.output_tokens+high.output_tokens}",flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true",help="Explicitly run real Gemini requests")
    args=parser.parse_args()
    if not args.live:
        parser.error("Use --live to opt into real Gemini API usage.")
    # No app/API imports before the ephemeral local endpoint is configured.
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    listener.bind(("127.0.0.1",0))
    listener.listen(128)
    port=listener.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    os.environ["MCP_PUBLIC_BASE_URL"]=base
    os.environ.pop("PYTHONOPTIMIZE",None)
    from app import database
    from app.ai_config import load_ai_config
    original=Path(database.DB_PATH).resolve()
    baseline=original_fingerprints(original)
    config=load_ai_config(require_api_key=True)
    require(config.provider=="gemini","Live verifier requires configured Gemini provider")
    print("Configured Gemini model:",config.model,flush=True)
    server=None
    thread=None
    server_errors=[]
    try:
        with TemporaryDirectory(prefix="twiggy_ai_live_") as tmp:
            isolated=Path(tmp).resolve()/"live.db"
            require(isolated!=original,"Database isolation failed")
            database.DB_PATH=isolated
            try:
                seed_fixture(database)
                from app.api import app
                from app.mcp_security import MCP_PUBLIC_BASE_URL
                require(urlsplit(MCP_PUBLIC_BASE_URL).hostname in {"127.0.0.1","localhost","::1"},
                        "MCP_PUBLIC_BASE_URL must be loopback for this isolated verification")
                require(Path(database.DB_PATH).resolve()==isolated,"Application changed isolated DB_PATH")
                import uvicorn
                server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,
                                                      lifespan="on",log_level="warning",access_log=False))
                def serve():
                    try:
                        server.run(sockets=[listener])
                    except BaseException as error:
                        server_errors.append(type(error).__name__)
                thread=threading.Thread(target=serve,name="twiggy-live-loopback",daemon=True)
                thread.start()
                deadline=time.monotonic()+20
                while not server.started and thread.is_alive() and time.monotonic()<deadline:
                    time.sleep(0.05)
                require(server.started and thread.is_alive(),"Loopback MCP server did not start")
                print("PASS: Actual Streamable HTTP MCP server started on loopback",flush=True)
                async def bounded_journey():
                    await asyncio.wait_for(run_journey(base),timeout=900)
                asyncio.run(bounded_journey())
            finally:
                if server is not None:
                    server.should_exit=True
                if thread is not None:
                    thread.join(timeout=20)
                    require(not thread.is_alive(),"Loopback MCP server did not stop")
                database.DB_PATH=original
    finally:
        listener.close()
        require(original_fingerprints(original)==baseline,
                "Original database fingerprint changed; stop other writers and investigate")
        print("PASS: Original database and sidecar fingerprints unchanged",flush=True)
    require(not server_errors,"Loopback server raised an error")
    print("ALL LIVE AI COMMERCE JOURNEYS PASSED",flush=True)

if __name__=="__main__":
    try:
        main()
    except LiveVerificationError as error:
        print("FAILED:",str(error),flush=True)
        sys.exit(1)
    except KeyboardInterrupt:
        print("STOPPED: live verification interrupted",flush=True)
        sys.exit(130)
    except Exception as error:
        # Avoid dumping provider responses, tokens or environment variables.
        print("FAILED:",type(error).__name__,"(no successful live verification claimed)",flush=True)
        sys.exit(1)
