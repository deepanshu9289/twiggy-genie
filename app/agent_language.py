"""Conservative, proposal-only language interpretation and read-only search repair."""
import re

# Curated common mistakes. No fuzzy matching of IDs, quantities, restrictions
# or final authorization, and no replacement of the persisted customer text.
ACTION_TYPOS = {
    "addd": "add", "aadd": "add", "ad": "add", "aad": "add",
    "puut": "put", "puit": "put", "incldue": "include",
    "remvoe": "remove", "remve": "remove", "remov": "remove",
    "deleete": "delete", "delte": "delete",
    "increse": "increase", "increaze": "increase", "incraese": "increase",
    "decrese": "decrease", "decrase": "decrease", "redcue": "reduce",
    "mkae": "make", "maek": "make", "chnage": "change", "chang": "change",
    "quanity": "quantity", "quantiy": "quantity", "udpate": "update",
    "cler": "clear", "claer": "clear", "cleer": "clear",
    "emty": "empty", "emtpy": "empty", "swpa": "swap",
    "replce": "replace", "repace": "replace", "swtich": "switch",
    "chekout": "checkout", "chekcout": "checkout", "checkot": "checkout",
    "oder": "order", "ordr": "order", "odrer": "order",
    "cancle": "cancel", "canel": "cancel", "cancal": "cancel",
    "crt": "cart", "crat": "cart", "krt": "cart", "plese": "please",
    "pls": "please", "plz": "please",
}
# Treat likely negation conservatively; do not convert it into an action.
NEGATIVE = re.compile(
    r"\b(?:no|not|never|dont|don['’]?t|dnot|dnt|do\s+n[ot]{1,3}|"
    r"donot|dunno|nahi|nahin|nhi|mat|mt|without|avoid|stop|"
    r"cannot|can't|cant|won't|wont|don't|unless|if)\b|मत|नहीं", re.I
)
CART_CONTEXT = re.compile(r"\b(?:cart|crt|crat|krt|quantity|quanity|quantiy|d[0-9]+)\b", re.I)

def proposal_text(text):
    """Normalize action spelling, only for deciding whether a proposal is allowed."""
    if not isinstance(text, str):
        return ""
    # 'ad' can refer to advertising; accept only with concrete cart context.
    def replace(match):
        word = match.group()
        if word == "ad" and not CART_CONTEXT.search(text):
            return word
        return ACTION_TYPOS.get(word, word)
    return re.sub(r"\b[a-z]+\b", replace, text.casefold())

def unsafe_proposal_language(text):
    return bool(NEGATIVE.search(text))

def single_item_selection_reply(text):
    """An invitation response is NOT permission to execute a pending action."""
    if not isinstance(text, str):
        return False
    text = " ".join(text.casefold().strip().rstrip(".!").split())
    return text in {
        "yes please", "yes, please", "yeah", "yep", "yess", "ye", "yse",
        "yes add it", "yes, add it", "yes add this", "add it please",
        "sure", "sure please", "okay", "ok", "haan please", "haa",
    }

def one_edit_apart(a, b):
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0]+1
                                  and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    if len(a) > len(b):
        a, b = b, a
    return any(b[:i] + b[i+1:] == a for i in range(len(b)))

def suggest_catalog_query(query, labels):
    """Unique one-edit token correction, only when no exact catalog phrase exists.

    The caller must rerun ALL original filters. Ambiguous terms remain unresolved.
    No IDs, numerical values, city, allergens, or diet arguments are corrected.
    """
    if not isinstance(query, str):
        return None
    query = " ".join(query.casefold().split())
    if not re.fullmatch(r"[a-z]+(?: [a-z]+){0,5}", query):
        return None
    texts = [" ".join(label.casefold().split()) for label in labels if isinstance(label, str)]
    if any(query in label for label in texts):
        return None
    vocabulary = set(word for label in texts for word in re.findall(r"\b[a-z]+\b", label))
    repaired = []
    for word in query.split():
        if word in vocabulary:
            repaired.append(word)
            continue
        if len(word) < 4:
            return None
        options = [candidate for candidate in vocabulary if len(candidate) >= 4
                   and one_edit_apart(word, candidate)]
        if len(options) != 1:
            return None
        repaired.append(options[0])
    candidate = " ".join(repaired)
    return candidate if candidate != query and any(candidate in label for label in texts) else None
