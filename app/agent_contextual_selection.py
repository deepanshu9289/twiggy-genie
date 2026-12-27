"""Conversation-grounded cart proposals. History grants context, never approval."""
from dataclasses import dataclass
import json
import re

from app.agent_contextual_intent import DishChoice, resolve_menu_reply, words
from app.agent_spoken_intent import classify_customer_approval
from app.agent_guardrails import suspicious_text, sanitize_untrusted_text
from app.agent_numbered_selection import NUMBER, DISH_ID, INVITE, displayed_choice, parse_choice
from app.agent_tool_activity import list_tool_events
from app.agent_customer_context import extract_reference_records
from app.conversation_service import get_conversation_history
from app.transaction_manager import database_transaction
from app.meal_categories import named_portion_request, base_name

MAX_HISTORY=10
# These are exact non-mutating legacy guard messages. Never skip arbitrary
# assistant/model text, new searches, order operations or successful mutations.
RECOVERY_MESSAGES={
    "Please explicitly specify the cart change you want. No change was made.",
    "Please identify a dish from the retrieved menu first, or specify its exact dish ID.",
    "Please choose a numbered dish from the latest verified menu, or specify the dish and quantity explicitly.",
    "There is no current proposal to confirm. What would you like to change?",
    "That reply did not unambiguously approve the pending change. No action was taken. Please request the change again and confirm the new proposal explicitly.",
    "I couldn't safely understand that confirmation. The old proposal is no longer active. Please request the dish again, then say 'yes, approve it' to confirm the new proposal.",
    "I couldn't match that number to a recent verified menu. Please ask me to show the dishes again, or tell me the exact dish name or dish ID and quantity. No cart change was made.",
    "The proposal expired. Please request a new change.",
}
CATALOG_TOOLS={"search_restaurants","get_menu"}

@dataclass(frozen=True)
class GroundedChoice:
    dish: DishChoice
    quantity: int
    source_text: str

@dataclass(frozen=True)
class ContextResolution:
    selection: GroundedChoice | None = None
    clarification: str | None = None

def verified_menu_options(text,events):
    if not isinstance(text,str) or suspicious_text(text) or len(text)>32000:
        return ()
    # Read every displayed option, not every dish in the raw menu. Only IDs
    # paired with their genuine catalog name are allowed.
    text=re.sub(r"\\([.*()\[\]-])",r"\1",text).replace("*","")
    matches=list(DISH_ID.finditer(text))
    if not matches or not INVITE.search(text[matches[-1].end():]):
        return ()
    shown=[]
    for number in dict.fromkeys(int(m.group(1)) for m in NUMBER.finditer(text)):
        entry=displayed_choice(text,number)
        if entry:shown.append(entry)
    if shown and len(shown)!=len(matches):
        return ()
    single = not shown and len(matches)==1
    if single:
        # Single-dish invitation: require a genuine name immediately before ID.
        shown=[(matches[0].group(1).upper(),text[:matches[0].start()].strip().splitlines()[-1])]
    verified={}
    for event in events:
        if event.get("event_type")!="SUCCEEDED" or event.get("tool_name") not in CATALOG_TOOLS:
            continue
        result=event.get("result")
        if not isinstance(result,dict):continue
        # Catalog response includes restaurant context; fall back to typed
        # reference extraction for older compatible result shapes.
        restaurants=result.get("restaurants") or [result.get("restaurant")]
        if not isinstance(restaurants,list):restaurants=[]
        for restaurant in restaurants:
            if not isinstance(restaurant,dict):continue
            name=restaurant.get("name",restaurant.get("restaurant_name",""))
            if restaurant.get("is_open") is False:continue
            dishes=restaurant.get("dishes",[])
            if not isinstance(dishes,list):continue
            for dish in dishes:
                if not isinstance(dish,dict):continue
                ident=dish.get("dish_id");label=dish.get("dish_name")
                if not isinstance(label,str) or not isinstance(name,str) or suspicious_text(name) or suspicious_text(label):continue
                price=dish.get("price")
                option=DishChoice(ident,label,name,price if type(price) is int and price>=0 else None)
                if isinstance(ident,str):verified.setdefault(ident,option)
        for record in extract_reference_records(result,limit=2000):
            ident=record.get("dish_id");name=record.get("dish_name",record.get("name"))
            rest=record.get("restaurant_name",record.get("restaurant",""))
            if isinstance(ident,str) and isinstance(name,str) and isinstance(rest,str) and not suspicious_text(name) and not suspicious_text(rest):
                verified.setdefault(ident,DishChoice(ident,name,rest))
    output=[]
    for ident,label in shown:
        option=verified.get(ident)
        if option and option not in output:
            shown_name=words(label);actual=words(option.dish_name)
            if shown_name==actual or (single and shown_name.endswith(" "+actual)):
                output.append(option)
    return tuple(output) if len(output)==len(shown) else ()

def recover_unclaimed_proposal(user_id,conversation_id,turn):
    """Only a never-claimed, superseded/expired add proposal may be re-proposed.
    A failed, unknown, rejected, or successful mutation must never be replayed.
    """
    with database_transaction() as conn:
        row=conn.execute("""SELECT arguments_json,proposal_text,state,approval_turn_id FROM agent_action_approvals
          WHERE user_id=? AND conversation_id=? AND proposal_turn_id=?
            AND tool_name='add_to_cart'""",(user_id,conversation_id,turn["id"])).fetchone()
    if not row or row["state"] not in {"SUPERSEDED","EXPIRED"} or row["approval_turn_id"] is not None or row["proposal_text"]!=turn.get("assistant_text"):
        return None
    args=json.loads(row["arguments_json"])
    name=re.search(r'^Proposed cart change: Add [0-9]+ unit\(s\) of ("(?:[^"\\]|\\.)*") from ("(?:[^"\\]|\\.)*")',row["proposal_text"])
    if not name or not re.fullmatch(r"D[0-9]{1,12}",str(args.get("dish_id"))) or type(args.get("quantity")) is not int or not 1<=args["quantity"]<=99:
        return None
    dish,restaurant=map(json.loads,name.groups())
    if suspicious_text(dish) or suspicious_text(restaurant):return None
    return DishChoice(args["dish_id"],dish,restaurant),args["quantity"]

def resolve_contextual_selection(user_id,conversation_id,turn_id,user_text):
    if not isinstance(user_text,str) or suspicious_text(user_text):return None
    history=get_conversation_history(user_id,conversation_id,limit=MAX_HISTORY)["turns"]
    if len(history)<2:return None
    current=history[-1]
    if current["id"]!=turn_id or current["status"]!="RUNNING" or current["user_text"]!=user_text or any(t["user_id"]!=user_id or t["conversation_id"]!=conversation_id for t in history):
        return None
    next_turn=current
    focus=None
    selected_proposal=None
    comparison_answer=None
    # Search only contiguous recent context. A new catalog call or unrelated
    # turn is a boundary. A previous failed clarification is not a new topic.
    for index in range(len(history)-2,-1,-1):
        turn=history[index]
        if turn["status"]!="COMPLETED" or turn["position"]+1!=next_turn["position"]:break
        next_turn=turn
        events=list_tool_events(user_id,conversation_id,turn["id"],limit=200)
        if any(e["tool_name"] not in CATALOG_TOOLS|{"view_cart"} for e in events):break
        answer=turn.get("assistant_text","")
        catalog=[e for e in events if e["tool_name"] in CATALOG_TOOLS]
        from app.agent_menu_comparison import PREFIX, INVITATION, comparison_focus
        from app.agent_numbered_selection import comparison_followup
        if (not events and comparison_followup(turn) and answer.startswith(PREFIX)
                and answer.endswith(INVITATION)):
            if comparison_answer is None:
                comparison_answer=answer
            continue
        if answer in RECOVERY_MESSAGES and not catalog:
            continue
        if answer.startswith("Proposed cart change: Add "):
            if selected_proposal is not None:break
            recovered=recover_unclaimed_proposal(user_id,conversation_id,turn)
            if recovered is None:break
            if catalog:
                # Only a successful fresh lookup of this same selected dish
                # can be crossed. A new search is always a boundary.
                if any(e["tool_name"]!="get_menu" or e["event_type"] not in {"STARTED","SUCCEEDED"} for e in catalog):
                    break
                if not any(e["event_type"]=="SUCCEEDED" and any(
                    rec.get("dish_id")==recovered[0].dish_id and words(rec.get("dish_name",rec.get("name","")))==words(recovered[0].dish_name)
                    for rec in extract_reference_records(e.get("result"),limit=2000)
                ) for e in catalog):break
            selected_proposal=recovered
            focus=recovered[0].dish_id
            continue
        # Read current or preceding source (a model or server may re-list the
        # same verified choices without a second catalog call).
        source=turn
        options=()
        for j in range(index,-1,-1):
            src=history[j]
            if src["status"]!="COMPLETED" or (j<index and src["position"]+1!=history[j+1]["position"]):break
            src_events=events if j==index else list_tool_events(user_id,conversation_id,src["id"],limit=200)
            if any(e["tool_name"] not in CATALOG_TOOLS|{"view_cart"} for e in src_events):break
            reads=[e for e in src_events if e["tool_name"] in CATALOG_TOOLS]
            if reads:
                options=verified_menu_options(answer,reads);source=src;break
        if not options:break
        if focus is None and comparison_answer is not None:
            focus=comparison_focus(comparison_answer,options)
        portion=named_portion_request(source.get("user_text"))
        default=selected_proposal[1] if selected_proposal else (portion[1] if portion else 1)
        # Legacy guard replies may be skipped only if the user's intervening
        # requests still refer to this menu, not an unrelated failed request.
        for between in history[index+1:-1]:
            msg=between.get("user_text","")
            if between.get("assistant_text") not in RECOVERY_MESSAGES:
                continue
            if (classify_customer_approval(msg)=="APPROVE" or parse_choice(msg) is not None
                    or words(msg) in {"item","dish","option"}
                    or resolve_menu_reply(msg,options,default,focus) is not None):
                continue
            return None
        result=resolve_menu_reply(user_text,options,default,focus)
        if result is None:
            # Legacy misunderstandings may have followed a legitimate named
            # choice. Reuse the customer's own most recent positive selection
            # for a later explicit "add this item", never a model guess.
            for intervening in reversed(history[index+1:-1]):
                if intervening.get("assistant_text") not in RECOVERY_MESSAGES:continue
                ref=resolve_menu_reply(intervening["user_text"],options,default)
                if ref and ref.selected and not ref.matched_reference:
                    focus=ref.selected.dish_id
                    break
            result=resolve_menu_reply(user_text,options,default,focus)
        elif result.matched_reference and result.selected is None and not focus:
            for intervening in reversed(history[index+1:-1]):
                if intervening.get("assistant_text") not in RECOVERY_MESSAGES:continue
                ref=resolve_menu_reply(intervening["user_text"],options,default)
                if ref and ref.selected and not ref.matched_reference:
                    result=resolve_menu_reply(user_text,options,ref.quantity,ref.selected.dish_id)
                    break
        if result is None:return None
        if result.selected:
            if portion and base_name(result.selected.dish_name)!=portion[0]:return None
            return ContextResolution(GroundedChoice(result.selected,result.quantity,source.get("user_text","")))
        lines=["I found several matching options. Which dish would you like to add to your cart?"]
        for i,option in enumerate(result.matches[:10],1):
            label=sanitize_untrusted_text(option.dish_name)
            rest=sanitize_untrusted_text(option.restaurant)
            line=f"{i}. {label} [Dish ID: {option.dish_id}]"
            if option.price is not None:line+=f" — Rs. {option.price}"
            if rest:line+=f" from {rest}"
            lines.append(line)
        lines.append("Which dish would you like to add to your cart?")
        return ContextResolution(clarification="\n".join(lines))
    # No verified menu source -> don't infer a choice even from stale proposal.
    return None
