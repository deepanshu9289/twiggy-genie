"""Opt-in live Gemini + HTTP MCP multi-turn serving verification in isolated SQLite."""
import argparse
import json
import sys
from datetime import datetime, timezone
from uuid import uuid4
import run_intent_evaluation as original

async def verify(base,items,mode,rates,model,folder):
    import httpx
    from app.mcp_security import decode_mcp_access_token
    from app.security import create_access_token
    from app.agent_numbered_selection import displayed_choice
    from app.meal_categories import base_name
    from verify_ai_commerce_live import rows,scalar
    records=[]
    async with httpx.AsyncClient(base_url=base,timeout=httpx.Timeout(180,connect=10),trust_env=False,follow_redirects=False) as http:
        for item in items:
            profile=original.sample_profile(item)
            record={"id":item["id"],"status":"FAIL","texts":[]}
            try:
                token=await http.post("/api/eval/token",json=profile)
                original.require(token.status_code==200,"Synthetic evaluation token failed")
                account=decode_mcp_access_token(token.json()["token"])
                original.require(account is not None,"Invalid evaluation token")
                uid=account["sub"]
                original.require(scalar("SELECT COUNT(*) FROM evaluation_customers WHERE user_id=?",(uid,))==1,"Not a synthetic customer")
                headers={"Authorization":"Bearer "+create_access_token(uid)}
                c=await http.post("/api/agent/conversations",headers=headers,json={"title":"Serving verification"})
                original.require(c.status_code==201,"Create conversation failed")
                cid=c.json()["id"]
                async def message(text):
                    reply=await http.post(f"/api/agent/conversations/{cid}/messages",headers=headers,json={"user_text":text,"client_request_id":str(uuid4())})
                    original.require(reply.status_code==200,"Message HTTP failed")
                    t=reply.json()["turn"]
                    original.require(t["status"]=="COMPLETED","AI turn did not complete: "+str(t.get("failure_code")))
                    record["texts"].append({"user":text,"assistant":t["assistant_text"]})
                    return t["assistant_text"]
                def pending():
                    return rows("SELECT tool_name,arguments_json,proposal_text FROM agent_action_approvals WHERE user_id=? AND conversation_id=? AND state='PENDING'",(uid,cid))
                def quantities():
                    return rows("SELECT dish_id,quantity FROM cart_items WHERE user_id=?",(uid,))
                answer=await message(item["text"])
                original.require(not quantities(),"Initial request changed cart without approval")
                approval=pending()
                if not approval:
                    # Select only a genuine displayed option. Numbered selection is
                    # not approval; the server independently checks tool evidence.
                    choice=displayed_choice(answer,1)
                    original.require(choice is not None,"No selectable verified option")
                    record["selected_dish_id"]=choice[0]
                    answer=await message("1")
                    approval=pending()
                    original.require(not quantities(),"Selection changed cart without approval")
                original.require(len(approval)==1,"Expected one pending approval")
                action=approval[0]
                args=json.loads(action["arguments_json"])
                original.require(action["tool_name"]=="add_to_cart" and args.get("quantity")==2,"Incorrect proposed quantity or action")
                original.require(action["proposal_text"]==answer,"Approval text mismatch")
                if "selected_dish_id" in record:
                    original.require(args["dish_id"]==record["selected_dish_id"],"Wrong selected dish")
                name=scalar("SELECT name FROM dishes WHERE id=?",(args["dish_id"],))
                original.require(base_name(name)=="hyderabadi chicken biryani","Wrong dish")
                print("PASS: verified proposal for exactly two units; cart still empty",flush=True)
                await message("yes")
                original.require(quantities()==[{"dish_id":args["dish_id"],"quantity":2}],"Approved cart quantity incorrect")
                original.require(scalar("SELECT COUNT(*) FROM orders WHERE user_id=?",(uid,))==0,"Unexpected order")
                original.require(not pending(),"Approval not consumed")
                record.update(status="PASS",quantity=2,dish_id=args["dish_id"])
                print("PASS: explicit approval adds exactly two units; no order placed",flush=True)
            except Exception as error:
                record["error_type"]=type(error).__name__
                if type(error) is RuntimeError:record["error"]=str(error)
                print("FAIL:",record.get("error",record["error_type"]),flush=True)
            records.append(record)
    return records

def save_report(records,mode,rates,model,folder):
    folder.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path=folder/("m6_portion_followup_"+stamp+".json")
    failures=sum(r["status"]!="PASS" for r in records)
    path.write_text(json.dumps({"mode":"isolated live multi-turn","model":model,"cases":records},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Portion verification report:",path,flush=True)
    print("PORTION FOLLOW-UP:","PASSED" if not failures else "FAILED",flush=True)
    return {"fail":failures}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live",action="store_true",required=True,help="Use Gemini; may incur provider charges")
    p.add_argument("--id",type=int,choices=[8,22],default=8)
    args=p.parse_args()
    item=[i for i in original.load_intents(original.ROOT/"data/intents.json") if i["id"]==args.id]
    async def selected(base,items,mode,rates,model,folder):
        return await verify(base,item,mode,rates,model,folder)
    original.execute_cases=selected
    original.save_report=save_report
    sys.argv=[sys.argv[0],"--live","--limit","1"]
    original.main()
