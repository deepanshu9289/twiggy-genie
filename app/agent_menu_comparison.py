"""Read-only comparisons limited to the customer's last verified displayed menu."""
from dataclasses import dataclass
import math
import re

from app.agent_guardrails import normalized, suspicious_text, sanitize_untrusted_text
from app.conversation_service import get_conversation_history
from app.agent_tool_activity import list_tool_events

PREFIX = "From your previous verified list, "
INVITATION = "Which dish would you like to add to your cart? You can use the original option number."
UNAVAILABLE = "I can't verify that comparison from a recent displayed menu. Please ask me to show the dishes again."
TOOLS = {"get_menu", "search_restaurants"}

def comparison_metric(text):
    """Recognize complete read-only follow-ups, not fresh searches or commands."""
    if not isinstance(text, str) or len(text)>240 or suspicious_text(text):
        return None
    clean = " ".join(normalized(text).strip().split()).rstrip("?! .")
    match = re.fullmatch(
        r"(?:please )?(?:which (?:one|dish|option|of these|of those|of them)|which of (?:these|those|the listed) (?:dishes|options))"
        r"(?: (?:has|is|was|takes|costs))?(?: the)? (.+?)(?: (?:among these|from the list|out of these))?(?: please)?",
        clean,
    )
    if not match:
        return None
    phrase = match.group(1)
    metrics = {
        "highest rating": ("rating",max), "best rating": ("rating",max),
        "highest rated": ("rating",max), "best rated": ("rating",max),
        "lowest rating": ("rating",min), "lowest rated": ("rating",min),
        "cheapest": ("price",min), "most affordable": ("price",min),
        "lowest price": ("price",min), "best price": ("price",min),
        "lowest cost": ("price",min), "best cost": ("price",min),
        "highest price": ("price",max), "highest cost": ("price",max),
        "most expensive": ("price",max), "fastest": ("prep_minutes",min),
        "least preparation time": ("prep_minutes",min), "lowest preparation time": ("prep_minutes",min),
        "shortest preparation time": ("prep_minutes",min), "highest preparation time": ("prep_minutes",max),
        "lowest spice level": ("spice_level",min), "least spicy": ("spice_level",min),
        "highest spice level": ("spice_level",max), "most spicy": ("spice_level",max),
        "spiciest": ("spice_level",max),
    }
    return metrics.get(phrase)

@dataclass(frozen=True)
class ComparedOption:
    number: int
    dish_id: str
    name: str
    restaurant: str
    value: float | int

def _valid_metric(value, key):
    if type(value) not in (int,float) or not math.isfinite(value):
        return False
    if key=="rating": return 0<=value<=5
    if key=="spice_level": return type(value) is int and 0<=value<=5
    return type(value) is int and value>=0

def _options(answer, events, metric):
    from app.agent_numbered_selection import NUMBER, DISH_ID, displayed_choice, label_matches
    if not isinstance(answer,str) or len(answer)>32000 or suspicious_text(answer):
        return ()
    clean=re.sub(r"\\([.*()\[\]-])",r"\1",answer).replace("*","")
    numbers=[int(m.group(1)) for m in NUMBER.finditer(clean)]
    if not numbers or len(numbers)>20 or len(set(numbers))!=len(numbers) or len(list(DISH_ID.finditer(clean)))!=len(numbers):
        return ()
    by_id={}
    for event in events:
        if event.get("event_type")!="SUCCEEDED" or event.get("tool_name") not in TOOLS:
            continue
        result=event.get("result")
        if not isinstance(result,dict) or result.get("status")!="ok":
            continue
        restaurants=result.get("restaurants", [result.get("restaurant")])
        if not isinstance(restaurants,list): continue
        for restaurant in restaurants:
            if not isinstance(restaurant,dict) or restaurant.get("is_open") is not True: continue
            rest=restaurant.get("name")
            if not isinstance(rest,str) or not rest or suspicious_text(rest): continue
            dishes=restaurant.get("dishes")
            if not isinstance(dishes,list): continue
            for dish in dishes:
                if not isinstance(dish,dict): continue
                ident,name,value=dish.get("dish_id"),dish.get("dish_name"),dish.get(metric)
                if not isinstance(ident,str) or not isinstance(name,str) or not name or suspicious_text(name): continue
                row=(name,rest,value)
                # Conflicting historical values are not reliable evidence.
                if ident in by_id and by_id[ident]!=row: by_id[ident]=None
                else: by_id[ident]=row
    found=[]
    for num in numbers:
        displayed=displayed_choice(clean,num)
        if not displayed: return ()
        ident,label=displayed
        row=by_id.get(ident)
        if not row or not label_matches(label,row[0]) or not _valid_metric(row[2],metric): return ()
        found.append(ComparedOption(num,ident,*row))
    if len({o.dish_id for o in found})!=len(found): return ()
    return tuple(found)

def compare_previous_menu(user_id,conversation_id,turn_id,user_text):
    parsed=comparison_metric(user_text)
    if parsed is None: return None
    metric,rank=parsed
    history=get_conversation_history(user_id,conversation_id,limit=8)["turns"]
    if not history: return UNAVAILABLE
    current=history[-1]
    if (current.get("id")!=turn_id or current.get("status")!="RUNNING"
            or current.get("user_text")!=user_text
            or any(t.get("user_id")!=user_id or t.get("conversation_id")!=conversation_id for t in history)):
        return UNAVAILABLE
    from app.agent_numbered_selection import comparison_followup
    for previous in reversed(history[:-1]):
        if previous["status"]!="COMPLETED" or previous["position"]+1!=current["position"]: return UNAVAILABLE
        events=list_tool_events(user_id,conversation_id,previous["id"],limit=200)
        if not events and comparison_followup(previous):
            current=previous
            continue
        if any(e.get("tool_name") not in TOOLS or e.get("event_type") not in {"STARTED","SUCCEEDED"} for e in events):
            return UNAVAILABLE
        options=_options(previous.get("assistant_text"),events,metric)
        if not options: return UNAVAILABLE
        best=rank(o.value for o in options)
        hits=[o for o in options if o.value==best]
        def line(o):
            value={"rating":f"{o.value:g}/5 rating","price":f"Rs. {o.value} listed price",
                   "prep_minutes":f"{o.value} min preparation","spice_level":f"{o.value}/5 spice level"}[metric]
            return f"option {o.number}: {sanitize_untrusted_text(o.name)} [Dish ID: {o.dish_id}] from {sanitize_untrusted_text(o.restaurant)} ({value})"
        text=PREFIX+("; ".join(line(o) for o in hits))
        text+=(". These options are tied." if len(hits)>1 else ".")
        return text+" Based on the earlier catalog snapshot; current details will be checked before any cart change. "+INVITATION
    return UNAVAILABLE

def comparison_focus(answer, options):
    """Only a unique explicitly displayed winner may focus a later reference."""
    if not isinstance(answer,str) or not answer.startswith(PREFIX) or not answer.endswith(INVITATION):
        return None
    from app.agent_numbered_selection import DISH_ID
    ids={m.group(1).upper() for m in DISH_ID.finditer(answer)}
    return next(iter(ids)) if len(ids)==1 and any(o.dish_id in ids for o in options) else None
