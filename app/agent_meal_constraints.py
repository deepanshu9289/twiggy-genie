"""Current-turn meal search constraints; no preference changes or write authority."""
from dataclasses import dataclass
import math
import re
import unicodedata

from app.agent_guardrails import sanitize_untrusted_text, current_user_text, suspicious_text
from app.address_validation import SUPPORTED_DELIVERY_CITIES, CITY_ALIASES
from app.meal_categories import requested_meal_kind, matches_meal_kind, named_portion_request, base_name

_NUM = r"([0-9]{1,7}(?:\.[0-9]{1,2})?)"
_MONEY = r"(?:₹|rs\.?|inr|rupees?)"
_TIME = r"(?:minutes?|mins?|min)\b"
_BUDGET_RX = re.compile(
    r"\b(?:under|below|less than|up to|upto|at most|within|budget(?: of| is)?|maximum(?: budget)?|max(?: budget)?)\s*"
    r"(?:" + _MONEY + r"\s*)?" + _NUM + r"(?![\d.])(?:\s*" + _MONEY + r"\b)?"
    r"(?!\s*(?:minutes?|mins?|hours?|hrs?|seconds?|people|servings?|items?|dishes?)\b)", re.I)
_HOUR_RX = re.compile(r"\b(?:within|under|in|by|at most|up to|no more than|less than)\s*([0-9]{1,2}(?:\.[0-9]{1,2})?)\s*(?:hours?|hrs?)\b", re.I)
_ETA_RX = re.compile(
    r"\b(?:within|under|in|by|at most|up to|no more than|less than)\s*([0-9]{1,4})\s*" + _TIME, re.I)
_SPICY_RX = re.compile(r"\b(?:spicy|spicey|extra spicy|hot and spicy|teekha|tikha)\b",re.I)
_NEG_SPICE_RX = re.compile(r"\b(?:not|no|less|mild|avoid|without|non|low)\s*(?:too\s+|very\s+)?(?:spicy|spice|spicey)\b|\bnot\s+too\s+spicy\b",re.I)
_GENERIC_QUERY = re.compile(r"(?:something\s+)?(?:spicy|spicey|food|meal|anything|vegetarian|veg)(?:\s+(?:food|meal|dish|dishes))?",re.I)

@dataclass(frozen=True)
class MealConstraints:
    budget: float | None = None
    eta: int | None = None
    min_spice: int = 0
    meal_kind: str = ""
    portion: tuple[str, int] | None = None

    @property
    def active(self):
        return self.budget is not None or self.eta is not None or self.min_spice > 0 or bool(self.meal_kind) or self.portion is not None

    def matches(self,dish):
        if not matches_meal_kind(dish.get("dish_name"), self.meal_kind):
            return False
        if self.portion and base_name(dish.get("dish_name")) != self.portion[0]:
            return False
        price=dish.get("price")
        if self.budget is not None and (type(price) not in (int,float) or not math.isfinite(price) or not 0<=price<=self.budget):
            return False
        eta=dish.get("eta_minutes")
        if self.eta is not None and (type(eta) not in (int,float) or not math.isfinite(eta) or not 0<=eta<=self.eta):
            return False
        spice=dish.get("spice_level")
        if self.min_spice and (type(spice) is not int or not self.min_spice<=spice<=5):
            return False
        return True

    def arguments(self,args):
        result=dict(args)
        for key,cap in (("max_price",self.budget),("max_eta_minutes",self.eta)):
            if cap is not None:
                current=result.get(key)
                if current is None or (type(current) in (int,float) and current>cap):
                    result[key]=cap
        if self.min_spice:
            existing=result.get("min_spice",0)
            if type(existing) is int:
                result["min_spice"]=max(existing,self.min_spice)
            q=result.get("query","")
            if isinstance(q,str) and _GENERIC_QUERY.fullmatch(q.strip()):
                result["query"]=""
        if self.meal_kind:
            result["meal_kind"]=self.meal_kind
            query=result.get("query","")
            if isinstance(query,str) and (_GENERIC_QUERY.fullmatch(query.strip()) or re.fullmatch(r"(?:light\s+)?(?:jain\s+|vegetarian\s+|veg\s+)?(?:desserts?|sweets?|dinner|lunch|breakfast|snacks?|main course|meal|food)(?:\s+(?:food|meal|dish|dishes))?",query.strip(),re.I)):
                result["query"]=""
        if self.portion:
            result["query"]=self.portion[0]
        return result

def parse_meal_constraints(text):
    portion=named_portion_request(text)
    text=unicodedata.normalize("NFKC",text).casefold().replace(",", "")
    times=[int(m.group(1)) for m in _ETA_RX.finditer(text) if 1<=int(m.group(1))<=1440]
    times.extend(int(float(m.group(1))*60) for m in _HOUR_RX.finditer(text) if 1<=float(m.group(1))*60<=1440)
    amounts=[]
    for m in _BUDGET_RX.finditer(text):
        # A time qualifier is not a price. Also reject a bare deadline followed by units.
        after=text[m.end():]
        if re.match(r"\s*(?:minutes?|mins?|hours?|hrs?|seconds?)\b",after):
            continue
        amount=float(m.group(1))
        if 0<amount<=10_000_000:
            amounts.append(amount)
    return MealConstraints(min(amounts) if amounts else None,min(times) if times else None,
                           3 if _SPICY_RX.search(text) and not _NEG_SPICE_RX.search(text) else 0, requested_meal_kind(text), portion)

CITY_CLARIFICATION = (
    "Which city should I search in? Choose Delhi, Mumbai, Bengaluru, Hyderabad, Chennai or Pune. "
    "I will keep your requested search limits. No order has been placed."
)

def resume_city_search(contents):
    """Carry the immediately preceding constrained search into a city-only reply."""
    if not isinstance(contents,list) or len(contents)<3:
        return "", ""
    previous, answer, current = contents[-3:]
    if not all(isinstance(m,dict) for m in (previous,answer,current)):
        return "", ""
    if previous.get("role")!="user" or answer.get("role")!="model" or current.get("role")!="user":
        return "", ""
    if answer.get("parts")!=[{"text":CITY_CLARIFICATION}]:
        return "", ""
    reply=current_user_text([current])
    if suspicious_text(reply):
        return "", ""
    name=unicodedata.normalize("NFKC",reply).casefold().strip().rstrip(".!?").strip()
    name=re.sub(r"^(?:in|search in|search)\s+","",name)
    name=re.sub(r"\s+please$","",name).strip()
    city=CITY_ALIASES.get(name)
    if city not in SUPPORTED_DELIVERY_CITIES:
        return "", ""
    prior=current_user_text([previous])
    if not prior or suspicious_text(prior) or not parse_meal_constraints(prior).active:
        return "", ""
    return prior, city

def matching_catalog_dishes(result,constraints,city=""):
    """Keep only authenticated, independently checked result records."""
    if not isinstance(result,dict) or result.get("status")!="ok":
        return []
    restaurants=result.get("restaurants")
    if restaurants is None:
        restaurants=[result.get("restaurant")]
    if not isinstance(restaurants,list):
        return []
    output=[]
    for restaurant in restaurants:
        if not isinstance(restaurant,dict) or restaurant.get("is_open") is not True:
            continue
        if city and restaurant.get("city",result.get("city"))!=city:
            continue
        for dish in restaurant.get("dishes",[]):
            if not isinstance(dish,dict) or not constraints.matches(dish):
                continue
            identifier=dish.get("dish_id")
            name=dish.get("dish_name")
            price=dish.get("price")
            if not isinstance(identifier,str) or not re.fullmatch(r"D[0-9]{1,12}",identifier,re.I):
                continue
            if not isinstance(name,str) or not name or type(price) is not int or price<0:
                continue
            label=sanitize_untrusted_text(name)
            rest=sanitize_untrusted_text(restaurant.get("name",""))
            if not isinstance(rest,str) or label.startswith("[untrusted") or rest.startswith("[untrusted"):
                continue
            output.append(dict(dish,dish_name=label,restaurant=rest))
    return output

def constrained_catalog_answer(dishes,constraints,needs_address=False,needs_city=False):
    if not dishes:
        if needs_city:
            return CITY_CLARIFICATION
        if needs_address and constraints.eta is not None:
            return "Please add a delivery address so I can verify the requested delivery time. No order has been placed."
        return ("I could not find a verified dish matching all your requested constraints. "
                "Would you like to change the search or explicitly adjust one of the temporary limits? No order has been placed.")
    # Concise, canonical presentation: no model-invented times, prices or claims.
    rows=["These catalog options match the requested search limits:"]
    options=list(dishes.values())
    if constraints.meal_kind:
        from app.meal_categories import base_name
        seen=set()
        distinct=[]
        for dish in options:
            key=base_name(dish["dish_name"])
            if key not in seen:
                distinct.append(dish)
                seen.add(key)
        options=distinct
    for index,dish in enumerate(options[:5],1):
        line=f"{index}. {dish['dish_name']} [Dish ID: {dish['dish_id']}] — Rs. {dish['price']} at {dish['restaurant']}"
        if constraints.portion:
            quantity=constraints.portion[1]
            line+=f"; {quantity} units: Rs. {dish['price'] * quantity} dish subtotal"
        if type(dish.get("eta_minutes")) is int:
            line+=f", estimated ETA: {dish['eta_minutes']} minutes"
        if type(dish.get("spice_level")) is int:
            line+=f", spice level: {dish['spice_level']}/5"
        rows.append(line)
    if constraints.portion:
        rows.append(f"Your requested quantity is {constraints.portion[1]} units. Choosing an option only creates a cart proposal; it does not add food yet.")
    rows.append("Delivery estimates are approximate; confirm allergens with the restaurant.")
    rows.append("Would you like to add this to your cart?" if len(options[:5])==1 else "Which dish would you like to add to your cart?")
    return "\n".join(rows)
