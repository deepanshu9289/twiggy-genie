"""Proposal-only interpretation of a customer's reply to verified dish choices.
No external access, no mutation and no approval inference.
"""
from dataclasses import dataclass
import re
import unicodedata
from app.agent_language import one_edit_apart, unsafe_proposal_language

@dataclass(frozen=True)
class DishChoice:
    dish_id: str
    dish_name: str
    restaurant: str = ""
    price: int | None = None

@dataclass(frozen=True)
class ContextChoice:
    matches: tuple[DishChoice, ...]
    quantity: int
    matched_reference: bool = False

    @property
    def selected(self):
        return self.matches[0] if len(self.matches) == 1 else None

def words(text):
    if not isinstance(text,str):return ""
    # Preserve digits; punctuation around a variant is not meaningful.
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC",text).casefold()))

_QTY = {v:i for i,v in enumerate(("one","two","three","four","five","six","seven","eight","nine","ten"),1)}
_PREFIX = re.compile(r"^(?:(?:please|okay|ok)\s+)*(?:(?:i (?:want|would like|need)(?: to add)?|i choose|i select|i ll have|i will have|can i have|could i have|give me|get me|(?:please )?add|put|choose|select|pick)\s+)?(?:the\s+)?")
_SUFFIX = re.compile(r"\s+(?:that i (?:mentioned|said|selected)(?: (?:earlier|before|above|up of))?|i mentioned(?: (?:earlier|before|above|up of))?|from the list|from above|for me|please|to (?:my|the|this) (?:cart|card)|in (?:my|the) (?:cart|card))$")
_REFER = re.compile(r"(?:this|that|it|this item|that item|this dish|that dish|this one|that one|the same|same one|same dish|same item|to this(?: the (?:cart|card))?)")
_BLOCK = re.compile(r"\b(?:if|unless|but|except|without|not|no|never|dont|don t|do not|avoid|instead|or|and|all|another|more|less|under|below|above rs|cheaper|expensive|allerg\w*|cancel|remove|replace|change|update|order|checkout|pay|price|cost|how|why|what|when|where|compare|show|men[u]|ingredient\w*|rating|calorie\w*|protein|healthy|recommend)\b")
def _similar(a,b):
    aa,bb=a.split(),b.split()
    if len(aa)!=len(bb):
        return False
    diffs=[(x,y) for x,y in zip(aa,bb) if x!=y]
    return len(diffs)==1 and min(map(len,diffs[0]))>=5 and all(x.isalpha() for x in diffs[0]) and one_edit_apart(*diffs[0])

def resolve_menu_reply(text, choices, default_quantity=1, focus_id=None):
    """Resolve positive selections only. Ambiguity returns every possible match.

    No partial substring search or fuzzy ID/quantity matching. Typo matching is
    limited to one edit in a name token, with a fresh user confirmation required.
    """
    if not isinstance(text,str) or not text.strip() or len(text)>240 or "?" in text or unsafe_proposal_language(text):
        return None
    if re.search(r'["“”\[\]{}<>;:\n]',text):
        return None
    raw=words(text)
    if _BLOCK.search(raw):
        return None
    raw=_PREFIX.sub("",raw,count=1).strip()
    while True:
        trimmed=_SUFFIX.sub("",raw).strip()
        if trimmed==raw:break
        raw=trimmed
    quantity=default_quantity
    count=re.match(r"^([1-9][0-9]?|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:(?:units?|portions?|servings?) (?:of )?)?",raw)
    if count:
        word=count.group(1);quantity=int(word) if word.isdigit() else _QTY[word]
        raw=raw[count.end():].strip()
    if not raw or type(quantity) is not int or not 1<=quantity<=99:
        return None
    options=tuple(dict.fromkeys(choices))
    if not options:return None
    if _REFER.fullmatch(raw):
        candidates=tuple(c for c in options if c.dish_id==focus_id) if focus_id else options
        return ContextChoice(candidates,quantity,True) if candidates else None
    exact=[]; fuzzy=[]
    for c in options:
        name=words(c.dish_name);base=words(c.dish_name.split("(",1)[0])
        aliases={name,base}
        if "(" in c.dish_name and c.dish_name.endswith(")"):
            variant=words(c.dish_name.rsplit("(",1)[1][:-1])
            if variant:aliases.update({variant+" "+base,variant,variant+" one"})
        restaurant=words(c.restaurant)
        if restaurant:
            aliases|={f"{n} from {restaurant}" for n in tuple(aliases)}
            aliases.add(restaurant)
        if raw in aliases:exact.append(c)
        elif any(_similar(raw,a) for a in aliases):fuzzy.append(c)
    matches=tuple(exact or fuzzy)
    return ContextChoice(matches,quantity) if matches else None
