"""Checkout preparation is not consent to place an order."""
import re

from app.agent_guardrails import normalized, suspicious_text, checkout_intent_allowed
from app.agent_language import proposal_text, single_item_selection_reply
from app.agent_spoken_intent import classify_customer_approval

LEGACY_INVITATION = "Would you like to review your cart and prepare a checkout preview?"
LEGACY_NO_PROPOSAL = "There is no current proposal to confirm. What would you like to change?"

# Parse the complete request, including restrictions, rather than deleting
# arbitrary negative clauses. Only these known preparation restrictions are
# accepted. Neither this parser nor the history resolver authorizes placement.
_PREVIEW = re.compile(
    r"(?:(?:please|can you|could you|i want to|i would like to|i need to)\s+)?"
    r"(?:(?:review|check|show)\s+(?:my |the )?(?:current )?cart\s+and\s+)?"
    r"(?:(?:prepare|create|generate|show|give me|review)\s+(?:(?:me |my |an? |the )?)(?:order|checkout)\s+preview"
    r"|(?:order|checkout)\s+preview|checkout(?:\s+(?:my|the)\s+cart)?|check out(?:\s+(?:my|the)\s+cart)?"
    r"|review\s+and\s+checkout|proceed\s+to\s+checkout)"
    r"(?:\s+for\s+(?:my|the)\s+cart)?"
    r"(?:\s+(?:if|only if)\s+(?:it is|it's|everything is|the cart is)\s+safe(?:\s+and\s+ready)?)?"
    r"(?:\s+please)?"
)
_RESTRICTION = re.compile(
    r"(?:do not|don't|dont|never)\s+place\s+(?:an? |the |my )?order(?:\s+yet)?"
    r"|(?:wait for|ask for)\s+(?:my )?(?:explicit )?confirmation(?:\s+before\s+placing\s+(?:an? |the |my )?order)?"
    r"|no\s+order\s+placement|preview\s+only"
)
_REVIEW_REPLY = re.compile(
    r"(?:yes|yeah|yep|sure|okay|ok)(?:\s+(?:please|review|review it|i want|i want to review|i review|prepare the preview|prepare checkout))?"
)

def explicit_preview_request(text):
    if not isinstance(text,str) or not text.strip() or len(text)>1000 or suspicious_text(text):
        return False
    clean=proposal_text(normalized(text))
    # Only complete clauses are accepted; a quoted or hypothetical instruction
    # cannot match. Question punctuation is allowed for a polite request only.
    # Split a conjunction only if it introduces an explicit preview-only
    # restriction. Unrecognized clauses (negation, condition, mutation) fail.
    clean = re.sub(
        r"\s*,?\s+but\s+(?=(?:do not|don't|dont|never)\s+place\s+)",
        ". ", clean,
    )
    parts=[p.strip() for p in re.split(r"[.!;]+",clean) if p.strip()]
    if not parts:
        return False
    first=" ".join(parts[0].split())
    if first.endswith("?") and first.startswith(("can you ","could you ")):
        first=first[:-1].strip()
    if not _PREVIEW.fullmatch(first):
        return False
    return all(_RESTRICTION.fullmatch(" ".join(p.split())) for p in parts[1:])

def preview_invitation_reply(text):
    """Broader yes-like speech is preparation-only, never final approval."""
    if not isinstance(text,str) or len(text)>100 or suspicious_text(text):
        return False
    clean=" ".join(normalized(text).strip().rstrip(".!'").split())
    return (
        classify_customer_approval(text)=="APPROVE"
        or single_item_selection_reply(text) and clean in {"yes please","yes, please","yeah","yep","sure","sure please","okay","ok"}
        or _REVIEW_REPLY.fullmatch(clean) is not None
    )

def previous_preview_invitation(conn, turn):
    """Recover only a contiguous legacy checkout loop rooted in a real request.

    Uses the authenticated current turn and its own conversation. No historical
    order credential is read or reused. Every preview must be generated anew.
    """
    if not preview_invitation_reply(turn["user_text"]):
        return False
    rows=conn.execute(
        """SELECT id,position,status,user_text,assistant_text
           FROM agent_turns WHERE user_id=? AND conversation_id=? AND position<?
           ORDER BY position DESC LIMIT 10""",
        (turn["user_id"],turn["conversation_id"],turn["position"])
    ).fetchall()
    expected=turn["position"]-1
    for row in rows:
        if row["position"]!=expected or row["status"]!="COMPLETED":
            return False
        expected-=1
        if row["assistant_text"] not in {LEGACY_INVITATION,LEGACY_NO_PROPOSAL}:
            return False
        # A failed, unknown or completed mutation is a hard boundary.
        events=conn.execute(
            """SELECT tool_name,event_type FROM agent_tool_events
               WHERE user_id=? AND conversation_id=? AND turn_id=? ORDER BY sequence""",
            (turn["user_id"],turn["conversation_id"],row["id"])
        ).fetchall()
        if any(e["tool_name"]!="view_cart" or e["event_type"] not in {"STARTED","SUCCEEDED"} for e in events):
            return False
        if sum(e["event_type"]=="STARTED" for e in events)!=sum(e["event_type"]=="SUCCEEDED" for e in events):
            return False
        if conn.execute(
            """SELECT 1 FROM agent_action_approvals WHERE user_id=? AND conversation_id=?
               AND (proposal_turn_id=? OR approval_turn_id=?) LIMIT 1""",
            (turn["user_id"],turn["conversation_id"],row["id"],row["id"])
        ).fetchone():
            return False
        if row["assistant_text"]==LEGACY_INVITATION and explicit_preview_request(row["user_text"]):
            return True
        if not preview_invitation_reply(row["user_text"]):
            return False
    return False

def recover_checkout_request(user_id,conversation_id,turn_id):
    from app.conversation_service import require_running_turn
    from app.transaction_manager import database_transaction
    with database_transaction() as conn:
        turn=require_running_turn(conn,user_id,conversation_id,turn_id)
        return previous_preview_invitation(conn,turn)

NEGATED_RE = re.compile(
    r"\b(?:don't|do not|dont|never|not|cancel)\s+(?:\w+\s+){0,3}(?:order|checkout|buy|purchase)\b"
    r"|(?:ऑर्डर|आर्डर)\s*(?:मत|नहीं)|\border\s+(?:mat|nahi|nahin)\b", re.IGNORECASE
)

def is_checkout_request(text):
    if explicit_preview_request(text):
        return True
    if not isinstance(text,str):
        return False
    clean=normalized(text).strip()
    # Information questions and conditions other than the narrowly supported
    # safety check must not trigger the legacy keyword fallback.
    if re.match(r"^(?:what|why|how|when|where|which|is|are|does|did)\b",clean):
        return False
    if re.search(r"\b(?:under|below|above|less than|more than|only if|unless)\b",clean):
        return False
    return checkout_intent_allowed(text) and not NEGATED_RE.search(text)


def preflight_order(user_id, conversation_id, turn_id):
    from app.transaction_manager import database_transaction
    from app.conversation_service import require_running_turn
    from app.order_service import build_order_snapshot
    with database_transaction(write=True) as conn:
        turn = require_running_turn(conn, user_id, conversation_id, turn_id)
        if not (is_checkout_request(turn["user_text"]) or previous_preview_invitation(conn, turn)):
            return None
        return build_order_snapshot(conn, turn["user_id"])
