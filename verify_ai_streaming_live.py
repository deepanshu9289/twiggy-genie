"""Explicit opt-in real Gemini SSE + authenticated HTTP + real MCP isolated journey."""
import json
import sys
from uuid import uuid4
import httpx
import verify_ai_commerce_live as live


async def parse_response(client,method,url,**kwargs):
    result=[]
    event=None
    data=[]
    async with client.stream(method,url,**kwargs) as response:
        live.require(response.status_code==200,f"Streaming HTTP status {response.status_code}")
        live.require(response.headers.get("content-type","").startswith("text/event-stream"),"Not an SSE response")
        async for line in response.aiter_lines():
            if line.startswith("event: "):
                event=line[7:]
            elif line.startswith("data: "):
                data.append(line[6:])
            elif not line and event is not None:
                payload=json.loads("\n".join(data))
                live.require(event not in ("paused","error"),"Streaming turn did not complete safely")
                result.append((event,payload))
                # Only safe event names and counts; no customer data or keys.
                if event=="tool_event":
                    print("LIVE:",payload["tool_name"],payload["event_type"],flush=True)
                elif event=="model_progress":
                    print("LIVE: Gemini frames",payload["provider_frames_received"],flush=True)
                event=None; data=[]
    live.require(bool(result) and result[-1][0]=="final","No committed final SSE event")
    live.require(result[-1][1]["turn"]["status"]=="COMPLETED","AI turn did not complete: " + str(result[-1][1]["turn"].get("failure_code")))
    return result


async def run_streaming_journey(base):
    import app.agent_mcp_client as m
    validate = m.validate_mcp_endpoint
    target = validate(base + "/mcp")
    m.validate_mcp_endpoint = lambda endpoint=None: validate(target if endpoint is None else endpoint)
    try:
        await _run_streaming_journey(base)
    finally:
        m.validate_mcp_endpoint = validate


async def _run_streaming_journey(base):
    from app.security import create_access_token
    user_id=await live.evaluation_customer(base,500)
    other_id=await live.evaluation_customer(base,500)
    headers={"Authorization":"Bearer "+create_access_token(user_id)}
    other={"Authorization":"Bearer "+create_access_token(other_id)}
    prefix=base+"/api/agent/conversations"
    async with httpx.AsyncClient(headers=headers,timeout=httpx.Timeout(180,connect=20),trust_env=False,follow_redirects=False) as client:
        response=await client.post(prefix,json={"title":"Real streaming verification"})
        live.require(response.status_code==201,"Unable to create HTTP conversation")
        cid=response.json()["id"]
        url=f"{prefix}/{cid}/messages/stream"
        key=str(uuid4())
        body={"user_text":"Search restaurants in Delhi for rice. Use search_restaurants, then get_menu for Verification Kitchen (R1). Show compatible dishes. Do not change cart.",
              "client_request_id":key}
        result=await parse_response(client,"POST",url,json=body)
        traces=[value for event,value in result if event=="tool_event"]
        live.require(any(e=="model_progress" and p["provider_frames_received"]>0 for e,p in result),
                     "No actual Gemini SSE frame received")
        live.require({p["tool_name"] for p in traces if p["event_type"]=="SUCCEEDED"} >= {"search_restaurants","get_menu"},
                     "No real catalog tool trace")
        final=result[-1][1]
        tid=final["turn"]["id"]
        live.require(live.cart_quantity(user_id)==0 and live.order_count(user_id)==0,"Discovery changed commerce data")
        print("PASS: Actual Gemini streaming, authenticated HTTP and real MCP tool traces",flush=True)
        replay=await parse_response(client,"GET",f"{prefix}/{cid}/turns/{tid}/stream?after_sequence={final['last_sequence']}")
        live.require(not any(event=="tool_event" for event,_ in replay),"Resume replayed acknowledged events")
        duplicate=await parse_response(client,"POST",url,json=body)
        live.require(duplicate[0][1]["created"] is False and duplicate[-1][1]["turn"]["id"]==tid,"Duplicate stream executed again")
        unauthorized=await client.get(f"{prefix}/{cid}/turns/{tid}/stream",headers=other)
        live.require(unauthorized.status_code==404,"Other customer could access stream")
        print("PASS: Resume, replay protection and customer isolation",flush=True)
        proposed=await parse_response(client,"POST",url,json={"user_text":"Add exactly one Paneer Rice, dish D1, to my cart.","client_request_id":str(uuid4())})
        pturn=proposed[-1][1]["turn"]
        approval=live.rows("SELECT * FROM agent_action_approvals WHERE proposal_turn_id=? AND state='PENDING'",(pturn["id"],))
        live.require(len(approval)==1 and approval[0]["tool_name"]=="add_to_cart" and approval[0]["proposal_text"]==pturn["assistant_text"],
                     "No exact durable cart approval")
        live.require(live.cart_quantity(user_id)==0,"Cart changed before explicit confirmation")
        confirmed=await parse_response(client,"POST",url,json={"user_text":"yes","client_request_id":str(uuid4())})
        events=[p for e,p in confirmed if e=="tool_event" and p["tool_name"]=="add_to_cart"]
        live.require([p["event_type"] for p in events]==["STARTED","SUCCEEDED"],"Confirmed write trace missing or duplicated")
        live.require(live.cart_quantity(user_id)==1 and live.order_count(user_id)==0,"Wrong verified cart outcome")
        print("PASS: Real streaming commerce proposal and explicit approval",flush=True)
    live.check_integrity()
    print("PASS: Streaming fixture SQLite and foreign key integrity",flush=True)


if __name__=="__main__":
    try:
        # Reuse the already verified real isolated harness, never the customer DB.
        live.run_journey=run_streaming_journey
        live.main()
        print("ALL LIVE AI STREAMING CHECKS PASSED",flush=True)
    except live.LiveVerificationError as error:
        print("FAILED:",str(error),flush=True)
        sys.exit(1)
    except KeyboardInterrupt:
        print("STOPPED: live streaming verification interrupted",flush=True)
        sys.exit(130)
    except Exception as error:
        print("FAILED:",type(error).__name__,flush=True)
        sys.exit(1)
