"""Ground a customer's affirmative reply to a single, verified dish invitation.

An affirmative reply without a pending approval can create only a proposal.
It cannot mutate a cart, approve an order, or bypass any commerce guard.
"""
import re

from app.agent_action_policy import classify_customer_approval
from app.agent_language import single_item_selection_reply
from app.agent_numbered_selection import verified_selection
from app.agent_customer_context import extract_reference_records
from app.agent_guardrails import normalized, suspicious_text
from app.agent_tool_activity import list_tool_events
from app.conversation_service import get_conversation_history

DISH_ID = re.compile(r"\bdish\s+id\s*:\s*\**\s*(D[0-9]{1,12})(?![\w-])", re.I)
INVITATION = re.compile(
    r"\b(?:would you like (?:me )?to add|you would like to add|"
    r"shall i add|should i add|want me to add|do you want to add)"
    r"\s+(?:this(?:\s+dish)?|it|one(?:\s+of\s+these)?)\s+to\s+(?:your|the)\s+cart\b",
    re.I
)


def single_dish_invitation(answer):
    if not isinstance(answer, str) or len(answer) > 32000 or suspicious_text(answer):
        return None
    answer = re.sub(r"\\([.*])", r"\1", answer).replace("*", "")
    matches = list(DISH_ID.finditer(answer))
    if len(matches) != 1:
        return None
    match = matches[0]
    # Reject multi-dish answers even if a second ID was shown without the label.
    all_ids = set(re.findall(r"(?<![\w-])D[0-9]{1,12}(?![\w-])", answer.upper()))
    if all_ids != {match.group(1).upper()}:
        return None
    tail = answer[match.end():]
    if not INVITATION.search(tail):
        return None
    # A recommendation invitation is distinct from a persisted approval prompt.
    if re.search(r"\breply\s+yes\s+to\s+(?:approve|confirm)\b", answer, re.I):
        return None
    return match.group(1).upper(), normalized(answer[:match.start()])[-250:]


def resolve_affirmative_selection(user_id, conversation_id, turn_id, user_text):
    if classify_customer_approval(user_text) != "APPROVE" and not single_item_selection_reply(user_text):
        return None
    turns = get_conversation_history(user_id, conversation_id, limit=5)["turns"]
    if len(turns) < 2:
        return None
    if any(t["user_id"] != user_id or t["conversation_id"] != conversation_id for t in turns):
        return None
    previous, current = turns[-2:]
    if (current["id"] != turn_id or current["status"] != "RUNNING"
            or current["user_text"] != user_text or previous["status"] != "COMPLETED"
            or previous["position"] + 1 != current["position"]):
        return None
    invitation = single_dish_invitation(previous.get("assistant_text"))
    if invitation is None:
        return None
    dish_id, label = invitation
    # The preceding response may have summarized a genuine tool result from
    # a recent turn. Only successful catalog reads belonging to this customer
    # and conversation are accepted; never trust the model's ID alone.
    for turn in reversed(turns[:-1]):
        if turn["status"] != "COMPLETED":
            continue
        for event in list_tool_events(user_id, conversation_id, turn["id"], limit=200):
            if event["event_type"] != "SUCCEEDED" or event["tool_name"] not in {"get_menu", "search_restaurants"}:
                continue
            for record in extract_reference_records(event["result"], limit=2000):
                name = record.get("dish_name", record.get("name"))
                if (record.get("dish_id") == dish_id and isinstance(name, str)
                        and name.strip() and not suspicious_text(name)
                        and re.search(r"(?<!\w)" + re.escape(normalized(name).strip()) + r"(?!\w)", label)):
                    return verified_selection(previous, dish_id, name)
    return None
