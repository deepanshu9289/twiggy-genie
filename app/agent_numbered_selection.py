"""Resolve numbered choices against recent verified menus, including safe recovery."""
import re
import unicodedata

from app.meal_categories import named_portion_request, base_name
from app.agent_customer_context import extract_reference_records
from app.agent_guardrails import normalized, suspicious_text
from app.agent_tool_activity import list_tool_events
from app.conversation_service import get_conversation_history

CHOICE = re.compile(r"(?:please\s+)?(?:(?:option|number|choice|pick|select|choose|optin|opton)\s+)?([1-9][0-9]?)(?:\s+please)?[.!]?", re.I)
NUMBER = re.compile(r"(?<!\S)([1-9१-९][0-9०-९]?)[.)](?=\s+\S)")
DISH_ID = re.compile(
    r"(?:\[\s*|\(\s*)?\bdish\s+id\s*:\s*(D[0-9]{1,12})(?![\w-])"
    r"(?:\s*[\])])?", re.I
)
ANY_ID = re.compile(r"(?<![\w-])D[0-9]{1,12}(?![\w-])", re.I)
INVITE = re.compile(
    r"(?:would you like (?:me )?to add|which (?:dish|option|one).*?add|"
    r"(?:choose|select|pick|tell me).*?add|add any).*?\bcart\b"
    r"|\bwhich (?:dish|option|one)(?: would you like| do you want) (?:to add|to choose)\b"
    r"|\b(?:choose|select|pick) (?:a|one|the) (?:numbered )?(?:dish|option)\b"
    r"|(?:कौन\s*(?:सी|सा|से)|किस)\s*(?:डिश|विकल्प|खाना).*?(?:कार्ट|जोड़|डाल|चुन)"
    r"|\b(?:kaun(?:si|sa|se)?|konsi|konsa|kis)\s+(?:dish|option|wala).*?(?:cart|add|dal|daal|chun)"
    r"|(?:विकल्प|डिश)\s+(?:चुनें|चुनिए|चुनो)"
    r"|\b(?:option|dish) (?:choose|select|pick) (?:karo|kar lo)\b",
    re.I | re.S
)
LEGACY_NUMBERED_HELP = (
    "Please choose a numbered dish from the latest verified menu, "
    "or specify the dish and quantity explicitly."
)
NUMBERED_SELECTION_HELP = (
    "I couldn't match that number to a recent verified menu. "
    "Please ask me to show the dishes again, or tell me the exact dish name "
    "or dish ID and quantity. No cart change was made."
)
MAX_HISTORY = 8

# Only explicit read-only comparison follow-ups may preserve old numbering.
# The comparison must have no tool calls, no new numbering and must still
# invite a cart choice. Never skip an unrelated turn, mutation or new search.
COMPARISON_QUESTION = re.compile(
    r"(?:(?:which (?:one|dish|option)(?: has| is)? (?:the )?(?:highest|best|lowest) (?:rating|price|cost))"
    r"|(?:which (?:one|dish|option) is (?:the )?(?:cheapest|most affordable|highest rated|best rated))"
    r"|(?:which (?:one|dish|option) has (?:the )?(?:highest|lowest) (?:spice level|preparation time)))"
    r"[?]?", re.I,
)
def comparison_followup(turn):
    question = turn.get("user_text")
    answer = turn.get("assistant_text")
    if not isinstance(question, str) or not isinstance(answer, str):
        return False
    clean = " ".join(normalized(question).split())
    from app.agent_menu_comparison import comparison_metric
    return bool((COMPARISON_QUESTION.fullmatch(clean) or comparison_metric(question) is not None)
                and not suspicious_text(answer)
                and not NUMBER.search(answer) and INVITE.search(answer))




class VerifiedDishSelection(str):
    """A server-resolved catalog ID carrying the customer's prior quantity."""
    def __new__(cls, dish_id, quantity):
        instance = super().__new__(cls, dish_id)
        instance.quantity = quantity
        return instance


def verified_selection(previous, dish_id, dish_name):
    portion = named_portion_request(previous.get("user_text"))
    if portion is not None and base_name(dish_name) != portion[0]:
        return None
    return VerifiedDishSelection(dish_id, portion[1] if portion else 1)


def parse_choice(text):
    if not isinstance(text, str):
        return None
    text = unicodedata.normalize("NFKC", text).strip().casefold()
    # Translate Devanagari digits only for whole selection replies, never IDs.
    text = text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    match = CHOICE.fullmatch(text)
    if match:
        return int(match.group(1))
    match = re.fullmatch(
        r"(?:(?:option|number|option number|विकल्प|नंबर|नम्बर)\s+)?"
        r"([1-9][0-9]?)(?:st|nd|rd|th)?\s*(?:wala|wali|one|वाला|वाली|नंबर|नम्बर)?[.!।]?",
        text,
    )
    if match:
        return int(match.group(1))
    # Explicit ordinal selection, not bare quantity words ("two", "do").
    ordinals = {
        "first":1,"second":2,"third":3,"fourth":4,"fifth":5,
        "pehla":1,"pahla":1,"pehli":1,"dusra":2,"doosra":2,
        "teesra":3,"tisra":3,"chautha":4,"panchva":5,
        "पहला":1,"पहली":1,"दूसरा":2,"दूसरी":2,"तीसरा":3,"तीसरी":3,
        "चौथा":4,"पाँचवाँ":5,"पांचवां":5,
    }
    match = re.fullmatch(r"(.+?)\s+(?:one|option|wala|wali|वाला|वाली|विकल्प)[.!।]?",text)
    return ordinals.get(match.group(1)) if match else None


def displayed_choice(answer, number):
    if not isinstance(answer, str) or suspicious_text(answer) or len(answer) > 32000:
        return None
    # Support Markdown as stored, including escaped dots/asterisks.
    answer = re.sub(r"\\([.*()\[\]-])", r"\1", answer).replace("*", "")
    options = list(NUMBER.finditer(answer))
    if not options:
        return None
    ids = list(DISH_ID.finditer(answer))
    if not ids:
        return None
    tail = answer[ids[-1].end():]
    if len(tail) > 1000 or not INVITE.search(tail):
        return None
    selected = []
    for index, match in enumerate(options):
        if int(match.group(1)) != number:
            continue
        end = options[index + 1].start() if index + 1 < len(options) else len(answer)
        body = answer[match.end():end]
        references = list(DISH_ID.finditer(body))
        if len(references) != 1 or len(ANY_ID.findall(body)) != 1:
            return None
        ref = references[0]
        # The label must also match the genuine returned dish later.
        label = body[:ref.start()].strip()
        selected.append((ref.group(1).upper(), label))
    return selected[0] if len(selected) == 1 else None


def label_matches(label, name):
    if not isinstance(name, str) or not name.strip() or suspicious_text(name):
        return False
    shown = normalized(label).replace("*", "").strip()
    expected = normalized(name).strip()
    if not shown.startswith(expected):
        return False
    remainder = shown[len(expected):].lstrip()
    return not remainder or remainder.startswith(("–", "—", "-", ":", "₹", "rs.", "("))


def resolve_numbered_selection(user_id, conversation_id, turn_id, user_text):
    number = parse_choice(user_text)
    if number is None:
        return None
    history = get_conversation_history(user_id, conversation_id, limit=MAX_HISTORY)["turns"]
    if len(history) < 2:
        return None
    current = history[-1]
    if (current["id"] != turn_id or current["status"] != "RUNNING"
            or current["user_text"] != user_text
            or any(t["user_id"] != user_id or t["conversation_id"] != conversation_id
                   for t in history)):
        return None
    # Walk back ONLY over exact, tool-free numbered clarification turns.
    # Never jump over a new search, a different request, an approval, an
    # incomplete turn, or a gap in conversation history.
    next_turn = current
    previous = None
    crossed_comparison = False
    for candidate in reversed(history[:-1]):
        if (candidate["status"] != "COMPLETED"
                or candidate["position"] + 1 != next_turn["position"]):
            return None
        is_help = candidate.get("assistant_text") in {
            LEGACY_NUMBERED_HELP, NUMBERED_SELECTION_HELP
        }
        if is_help and parse_choice(candidate.get("user_text")) is not None:
            if list_tool_events(user_id, conversation_id, candidate["id"], limit=1):
                return None
            next_turn = candidate
            continue
        if comparison_followup(candidate):
            if list_tool_events(user_id, conversation_id, candidate["id"], limit=200):
                return None
            crossed_comparison = True
            next_turn = candidate
            continue
        previous = candidate
        break
    if previous is None:
        return None
    shown = displayed_choice(previous.get("assistant_text"), number)
    if shown is None:
        return None
    dish_id, label = shown
    # The latest displayed menu may be a summary of a previous authenticated
    # result. Resolve ONLY the displayed ID and exact name, never fall back
    # to the numbering of an older menu. If the source itself made a catalog
    # read (including a failed read), that read is authoritative.
    source_index = history.index(previous)
    next_source = previous
    for candidate in reversed(history[:source_index+1]):
        if candidate["status"] != "COMPLETED":
            break
        if candidate is not previous and candidate["position"]+1 != next_source["position"]:
            break
        next_source = candidate
        events = list_tool_events(user_id, conversation_id, candidate["id"], limit=200)
        catalog = [event for event in events if event["tool_name"] in {"get_menu","search_restaurants"}]
        for event in catalog:
            if event["event_type"] != "SUCCEEDED":
                continue
            for record in extract_reference_records(event["result"], limit=2000):
                name = record.get("dish_name",record.get("name"))
                if record.get("dish_id") == dish_id and label_matches(label,name):
                    selected = verified_selection(previous,dish_id,name)
                    if selected is not None and crossed_comparison:
                        # Carry original search constraints into fresh menu validation.
                        selected.source_text = candidate.get("user_text", previous.get("user_text", ""))
                        selected.dish_name = name
                    return selected
        if catalog:
            break
    return None
