"""Deterministic meal-category taxonomy for the supplied catalog, not allergen inference."""
import re
import unicodedata

MEAL_KINDS = {"dessert","main","light","snack","breakfast"}
DESSERT = {"chocolate brownie","fruit custard","gulab jamun","peanut chikki","rasmalai"}
MAIN = {"aloo paratha","butter chicken","chettinad chicken","chilli paneer","chole bhature","crab masala",
        "dal makhani","egg biryani","egg fried rice","fish fry","grilled chicken bowl","hyderabadi chicken biryani",
        "jeera rice","kadai paneer","kung pao chicken","lemon rice","millet khichdi","mutton biryani",
        "paneer biryani","paneer butter masala","prawn curry","rogan josh","schezwan fried rice",
        "veg dum biryani","veg hakka noodles","veg manchurian","veg thali","masala dosa","mysore masala dosa",
        "idli sambar","rava upma","paneer tikka salad","quinoa salad","sprouts chaat"}
LIGHT = {"idli sambar","millet khichdi","quinoa salad","paneer tikka salad","rava upma","lemon rice","sprouts chaat"}
SNACK = {"bhel puri","chicken kathi roll","dabeli","medu vada","pani puri","pav bhaji","sprouts chaat","vada pav"}
BREAKFAST = {"aloo paratha","idli sambar","masala dosa","mysore masala dosa","medu vada","rava upma","millet khichdi"}

def base_name(name):
    if not isinstance(name,str):return ""
    name=unicodedata.normalize("NFKC",name).casefold()
    return " ".join(name.split("(",1)[0].split())

def matches_meal_kind(name,kind):
    if not kind:return True
    return base_name(name) in {"dessert":DESSERT,"main":MAIN,"light":LIGHT,"snack":SNACK,"breakfast":BREAKFAST}.get(kind,set())

def requested_meal_kind(text):
    if not isinstance(text,str):return ""
    text=unicodedata.normalize("NFKC",text).casefold()
    # Do not override an explicit named dish. Negated or competing categories need clarification from the model.
    names=DESSERT|MAIN|LIGHT|SNACK|BREAKFAST
    if any(re.search(r"\b"+re.escape(name)+r"\b",text) for name in names):
        return ""
    if re.search(r"\b(?:no|not|avoid|without)\s+(?:a\s+)?(?:desserts?|sweets?|dinner|lunch|breakfast|snacks?)\b",text):
        return ""
    if re.search(r"\b(?:desserts?|sweet dish|something sweet|mithai)\b",text):return "dessert"
    if re.search(r"\b(?:light|lightweight)\b",text) and re.search(r"\b(?:lunch|dinner|meal|food)\b",text):return "light"
    if re.search(r"\b(?:lunch|dinner|main course|main meal)\b",text):return "main"
    if re.search(r"\bbreakfast\b",text):return "breakfast"
    if re.search(r"\b(?:snack|snacks|street food)\b",text):return "snack"
    return ""

# A narrowly scoped, named serving request can create a proposal, never approval.
_PORTIONS = dict(zip(("one","two","three","four","five","six","seven","eight","nine","ten"),range(1,11)))
_PORTION_NUMBER = r"(?:[1-9][0-9]?|one|two|three|four|five|six|seven|eight|nine|ten)"
_PORTION_NAMES = DESSERT | MAIN | LIGHT | SNACK | BREAKFAST
_PORTION_ALIASES = {"chicken biryani":"hyderabadi chicken biryani"}

def named_portion_request(text):
    """Return (canonical dish, quantity) for a positive, explicit whole request."""
    if not isinstance(text,str):
        return None
    text=" ".join(unicodedata.normalize("NFKC",text).casefold().strip().rstrip(".!").split())
    # No arbitrary suffixes, negations, questions, or instructions from retrieved data.
    prefix=r"(?:(?:please\s+)?(?:order|get me|i want|i would like|add)\s+)?"
    first=re.fullmatch(prefix+r"(.+?)\s+for\s+("+_PORTION_NUMBER+r")(?:\s+(?:people|servings))?(?:\s+please)?",text)
    second=re.fullmatch(prefix+r"("+_PORTION_NUMBER+r")\s+(.+?)(?:\s+for the office|\s+please)?",text)
    if first:
        name,count=first.groups()
    elif second:
        count,name=second.groups()
    else:
        return None
    name=_PORTION_ALIASES.get(name,name)
    if name not in _PORTION_NAMES and name.endswith("s"):
        name=name[:-1]
    name=_PORTION_ALIASES.get(name,name)
    if name not in _PORTION_NAMES:
        return None
    return name, int(count) if count.isdigit() else _PORTIONS[count]
