"""Resume the original M6 evaluation in paced batches. Real Gemini calls are opt-in."""
from argparse import ArgumentParser
import asyncio
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import sys
import tempfile

import run_intent_evaluation as original

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "reports"
CHECKPOINT = FOLDER / "intent_evaluation_resume.json"

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8", newline="\n") as handle:
        temp = Path(handle.name)
        json.dump(payload,handle,indent=2,ensure_ascii=False,allow_nan=False)
        handle.write("\n")
    try:
        os.replace(temp,path)
    finally:
        if temp.exists():temp.unlink()

def validate_record(record, items):
    key=record.get("id")
    require(type(key) is int and key in items,"Unexpected sample ID")
    item=items[key]
    require(record.get("text")==item["text"] and record.get("expect")==item["expect"]
            and record.get("profile")==original.sample_profile(item),"Sample data differs from original dataset")
    require(record.get("status") in {"PASS","FAIL","REVIEW"},"Invalid case status")
    require(type(record.get("latency_ms")) in (int,float) and math.isfinite(record["latency_ms"])
            and record["latency_ms"]>=0,"Invalid latency")
    return key

def completed(record):
    # A failed constraint evaluation after a completed AI turn remains a real failure.
    return record.get("turn_status") == "COMPLETED"

def load_state(source,items,path=CHECKPOINT):
    if path.exists():
        require(source is None,"Checkpoint already exists; omit --source to resume it")
        state=json.loads(path.read_text(encoding="utf-8"))
        require(state.get("version")==1,"Unknown checkpoint format")
    else:
        require(source is not None,"Provide --source with the original live report on first run")
        data=json.loads(source.read_text(encoding="utf-8"))
        require(data.get("summary",{}).get("mode")=="live","Source must be a live evaluation report")
        state={"version":1,"model":data["model"],"source_report":source.name,
               "attempts":{},"last_updated":datetime.now(timezone.utc).isoformat()}
        for record in data["cases"]:
            key=str(validate_record(record,items))
            require(key not in state["attempts"],"Duplicate source case")
            state["attempts"][key]=[record]
    require(isinstance(state.get("model"),str) and state["model"],"Missing source model")
    for key,history in state["attempts"].items():
        require(isinstance(history,list) and bool(history),"Invalid history")
        for record in history:
            require(str(validate_record(record,items))==key,"Mismatched record ID")
    return state

def latest_records(state):
    return [state["attempts"][k][-1] for k in sorted(state["attempts"],key=int)]

def outstanding(state,items):
    return [item for key,item in sorted(items.items())
            if str(key) not in state["attempts"] or not completed(state["attempts"][str(key)][-1])]

def resumed_summary(state,items,rates):
    records=latest_records(state)
    measured=[r for r in records if completed(r)]
    stats=original.summary(records,"live",rates)
    stats["target_cases"]=len(items)
    stats["completed_live_cases"]=len(measured)
    stats["incomplete_cases"]=len(items)-len(measured)
    stats["competition_minimum_met"]=len(measured)>=25
    stats["all_sample_turns_completed"]=len(measured)==len(items)
    stats["completed_case_success_rate"]=sum(r["status"]=="PASS" for r in measured)/len(measured) if measured else None
    # Keep the original strict attempted-case rate, and also report the denominator of all target cases.
    stats["automated_success_all_targets"]=sum(r["status"]=="PASS" for r in measured)/len(items)
    stats["completed_case_average_tool_calls"]=sum(r["tool_calls"] for r in measured)/len(measured) if measured else None
    stats["completed_case_average_latency_ms"]=sum(r["latency_ms"] for r in measured)/len(measured) if measured else None
    history=[r for attempts in state["attempts"].values() for r in attempts]
    stats["total_attempts_including_retries"]=len(history)
    stats["recorded_all_attempts_input_tokens"]=sum(r.get("input_tokens",0) for r in history)
    stats["recorded_all_attempts_output_tokens"]=sum(r.get("output_tokens",0) for r in history)
    stats["recorded_all_attempts_estimated_cost_usd"]=original.estimate_cost(
        stats["recorded_all_attempts_input_tokens"],stats["recorded_all_attempts_output_tokens"],*rates)
    return stats

def output(state,items,rates,folder=FOLDER,write_readme=True):
    stats=resumed_summary(state,items,rates)
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path=folder/f"intent_evaluation_resumed_{stamp}.json"
    atomic_json(path,{"created_at_utc":stamp,"model":state["model"],"source_report":state["source_report"],
                      "summary":stats,"cases":latest_records(state),"attempt_history":state["attempts"]})
    print(json.dumps(stats,indent=2),flush=True)
    print("Combined report:",path,flush=True)
    if write_readme and stats["competition_minimum_met"]:
        # Retain the original README outside its bounded evaluation section.
        readme=ROOT/"README.md"
        old=readme.read_text(encoding="utf-8") if readme.exists() else "# Twiggy Genie\n"
        start="<!-- TWIGGY_M6_EVAL_START -->"; end="<!-- TWIGGY_M6_EVAL_END -->"
        cost=stats["recorded_all_attempts_estimated_cost_usd"]
        section="\n".join([start,"## M6 — Resumed sample-intent evaluation","",
            f"Model: {state['model']}. Completed live turns: {stats['completed_live_cases']}/{len(items)}.",
            f"Automated PASS: {stats['pass']}; latest FAIL: {stats['fail']}; REVIEW: {stats['review']}.",
            f"Strict success across all 40 target samples: {100*stats['automated_success_all_targets']:.1f}%.",
            f"Detected constraint violation cases: {stats['constraint_violation_cases']}.",
            f"Mean completed-case MCP calls: {stats['completed_case_average_tool_calls']:.2f}; mean completed-case latency: {stats['completed_case_average_latency_ms']:.0f} ms.",
            f"Recorded tokens including retries: {stats['recorded_all_attempts_input_tokens']} input / {stats['recorded_all_attempts_output_tokens']} output.",
            "Estimated recorded-token cost: unavailable (rates not provided)." if cost is None else f"Estimated recorded-token cost: USD {cost:.6f}.",
            "Incomplete turns and semantic REVIEW cases are not counted as task successes. Provider outages and previous attempts remain in the report.",
            "Cost excludes any unrecorded provider usage; this is not a billing receipt.",
            f"Detailed report: `{path.relative_to(ROOT).as_posix()}`.",end,""])
        if start in old and end in old:
            a=old.index(start);b=old.index(end,a)+len(end)
            old=old[:a]+section+old[b:]
        else:old=old.rstrip()+"\n\n"+section
        readme.write_text(old,encoding="utf-8")
    return stats

def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,help="Original live JSON; only on first run")
    parser.add_argument("--live",action="store_true",help="Opt in to real Gemini API usage")
    parser.add_argument("--report-only",action="store_true",help="No Gemini calls; print current combined report")
    parser.add_argument("--batch",type=int,default=3)
    parser.add_argument("--pause",type=int,default=60,help="Seconds between cases within a batch")
    parser.add_argument("--input-usd-per-million",type=original.rate)
    parser.add_argument("--output-usd-per-million",type=original.rate)
    args=parser.parse_args()
    require(args.live != args.report_only,"Choose either --live or --report-only")
    require(1<=args.batch<=10 and 0<=args.pause<=3600,"Invalid batch or pause")
    rates=(args.input_usd_per_million,args.output_usd_per_million)
    require((rates[0] is None)==(rates[1] is None),"Supply both token rates or neither")
    items={item["id"]:item for item in original.load_intents(ROOT/"data/intents.json")}
    source=args.source.resolve() if args.source is not None else None
    # Only a report selected from the local project reports directory is accepted.
    if source is not None:
        require(source.parent==FOLDER.resolve() and source.is_file(),"Source must be inside reports/")
    state=load_state(source,items)
    atomic_json(CHECKPOINT,state)
    todo=outstanding(state,items)
    print(f"Completed: {len(items)-len(todo)}/{len(items)}; remaining: {len(todo)}",flush=True)
    if args.report_only or not todo:
        output(state,items,rates)
        return
    actual_execute=original.execute_cases
    async def paced(base,unused,mode,unused_rates,model,folder):
        require(model==state["model"],"Configured model differs from original report; restore that model or start a separate evaluation")
        require(mode=="live","Expected live mode")
        done=[]
        for index,item in enumerate(todo[:args.batch]):
            print(f"Resuming original intent {item['id']}",flush=True)
            records=await actual_execute(base,[item],mode,rates,model,folder)
            require(len(records)==1,"Unexpected result length")
            record=records[0]
            validate_record(record,items)
            state["attempts"].setdefault(str(item["id"]),[]).append(record)
            state["last_updated"]=datetime.now(timezone.utc).isoformat()
            atomic_json(CHECKPOINT,state)
            done.append(record)
            if not completed(record):
                print("PAUSED: AI turn incomplete. Check Gemini quota/service and resume later. No further requests sent.",flush=True)
                break
            if index+1<min(len(todo),args.batch):
                print(f"Saved checkpoint; waiting {args.pause} seconds",flush=True)
                await asyncio.sleep(args.pause)
        return done
    def save_combined(records,mode,ignored_rates,model,folder):
        stats=output(state,items,rates,folder)
        print(f"Completed: {stats['completed_live_cases']}/{len(items)}; remaining: {stats['incomplete_cases']}",flush=True)
        return stats
    original.execute_cases=paced
    original.save_report=save_combined
    try:
        sys.argv=[sys.argv[0],"--live","--limit",str(len(items))]
        original.main()
    finally:
        original.execute_cases=actual_execute

if __name__=="__main__":
    try:main()
    except KeyboardInterrupt:
        print("Stopped. Completed checkpoints retained.")
        sys.exit(130)
    except Exception as error:
        print("Resume stopped:",type(error).__name__)
        if type(error) is RuntimeError:print(str(error))
        sys.exit(1)
