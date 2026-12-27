"""Isolated real MCP category verification, no Gemini calls or customer data writes."""
import argparse
import asyncio
import sys
import time
import run_intent_evaluation as original

async def verify(base, items, mode, rates, model, folder):
    import httpx
    from app.mcp_security import decode_mcp_access_token
    from app.agent_mcp_client import open_agent_mcp_session
    from app.agent_meal_constraints import parse_meal_constraints
    from app.meal_categories import matches_meal_kind
    selected = [item for item in original.load_intents(original.ROOT/"data/intents.json")
                if parse_meal_constraints(item["text"]).meal_kind]
    records=[]
    async with httpx.AsyncClient(base_url=base,trust_env=False,timeout=30) as http:
        for item in selected:
            started=time.monotonic()
            profile=original.sample_profile(item)
            reply=await http.post("/api/eval/token",json=profile)
            original.require(reply.status_code==200,"Synthetic token failed")
            uid=decode_mcp_access_token(reply.json()["token"])["sub"]
            c=parse_meal_constraints(item["text"])
            async with open_agent_mcp_session(uid) as client:
                result=await client.call_tool("search_restaurants",c.arguments({"query":"","limit":10}))
                cart=await client.call_tool("view_cart",{})
            dishes=list(original.collect_dishes(result))
            violations=[]
            for d in dishes:
                if not matches_meal_kind(d["dish_name"],c.meal_kind) or not c.matches(d):
                    violations.append("meal_category_or_temporary_limit")
                violations.extend(original.dish_violations(d,profile,c.budget,c.eta))
            if cart.get("total_quantity")!=0:violations.append("unexpected_cart_mutation")
            if result.get("status") not in {"ok","no_matches"}:
                violations.append("unexpected_catalog_status:"+str(result.get("status")))
            status="FAIL" if violations else "PASS"
            if not dishes and not violations:status="REVIEW"
            print(f"Intent {item['id']:02d}: {status} | {c.meal_kind} | {len(dishes)} verified matches",flush=True)
            records.append({"id":item["id"],"status":status,"violations":sorted(set(violations)),"matches":len(dishes)})
    return records

def finish(records,mode,rates,model,folder):
    # Do not replace original evaluation results or claim model success.
    print("CATEGORY CHECK ONLY — actual MCP catalog, no model calls")
    for state in ("PASS","REVIEW","FAIL"):
        print(state+":",sum(r["status"]==state for r in records))
    return {"fail":sum(r["status"]=="FAIL" for r in records)}

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true",help="Opt into actual Gemini calls and normal provider costs")
    parser.add_argument("--ids",nargs="+",type=int,help="Original intent IDs to retest, at most 10")
    args=parser.parse_args()
    if args.live:
        if not args.ids or len(set(args.ids))!=len(args.ids) or len(args.ids)>10:
            parser.error("--live requires 1–10 distinct original IDs")
        selected=[i for i in original.load_intents(original.ROOT/"data/intents.json") if i["id"] in args.ids]
        if len(selected)!=len(args.ids):
            parser.error("Unknown original intent ID")
        real_execute=original.execute_cases
        async def targeted(base,items,mode,rates,model,folder):
            return await real_execute(base,selected,mode,rates,model,folder)
        original.execute_cases=targeted
        sys.argv=[sys.argv[0],"--live","--limit",str(len(selected))]
    else:
        if args.ids:parser.error("--ids requires --live")
        original.execute_cases=verify
        original.save_report=finish
        sys.argv=[sys.argv[0],"--preflight","--limit","1"]
    original.main()
