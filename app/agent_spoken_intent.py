"""Strict full-message parsing for spoken commerce requests; no model or database access."""
import re
import unicodedata

APPROVAL_WORDS = frozenset({

    "yes",

    "confirm",

    "approve",

    "yes confirm",

    "i confirm",
    "yes please",
    "yes, please",
    "yes go ahead",
    "yes, go ahead",
    "please proceed",
    "yes approve it",
    "yes approved it",
    "yes i approve it",
    "yes i approve",
    "i approve",
    "i approve it",
    "approve it",
    "confirm it",
    "yes confirm it",
    "yes i confirm",
    "confirm this change",
    "yes confirm this change",
    "yes confirm this order",
    "yes, approve it",
    "yes, approved it",
    "yes, confirm it",
    "haan kar do",
    "haan confirm karo",
    "हाँ कर दो",

    "haan",

    "han",

    "ha",

    "हाँ",

    "हां",

    "जी हाँ"
})


REJECTION_WORDS = frozenset({

    "no",

    "reject",

    "do not proceed",

    "don't proceed",

    "nahi",

    "nahin",

    "ना",

    "नहीं"
})


def classify_customer_approval(user_text):

    if not isinstance(user_text, str):

        return "AMBIGUOUS"

    normalized = unicodedata.normalize(

        "NFKC",

        user_text
    )

    normalized = " ".join(

        normalized.casefold().split()
    )

    normalized = normalized.rstrip(".!").strip()

    # Whole-utterance reaffirmation, not a fuzzy approval. "I said yes"
    # can confirm only an immediately preceding, still-valid server proposal.
    if re.fullmatch(r"i (?:just )?(?:said|say),? yes", normalized):
        return "APPROVE"

    if normalized in APPROVAL_WORDS:

        return "APPROVE"

    if normalized in REJECTION_WORDS:

        return "REJECT"

    # Mixed instructions, conditional approvals
    # and quoted statements must not be treated
    # as unconditional customer authorization.

    return "AMBIGUOUS"


def classify_pending_approval(user_text, tool_name):
    """Allow action-matched whole-utterance confirmations only for a live proposal.
    A cart-add phrase must never authorize an order, cancellation or removal.
    """
    decision = classify_customer_approval(user_text)
    if decision != "AMBIGUOUS" or tool_name != "add_to_cart" or not isinstance(user_text, str):
        return decision
    clean = " ".join(unicodedata.normalize("NFKC", user_text).casefold().split())
    clean = clean.rstrip(".!").strip()
    if re.fullmatch(
        r"(?:yes|i said yes)(?:,)? (?:please )?add (?:it|this|this item|that item)"
        r"(?: to (?:my|the) cart)?(?: please)?", clean
    ):
        return "APPROVE"
    return "AMBIGUOUS"


def explicit_dish_selection(user_text):
    """Whole-turn catalog ID selection, including common speech transcription.
    A bare number is still a menu choice, never treated as a catalog ID.
    Never infer a quantity, approval, or different ID from mixed instructions.
    """
    if not isinstance(user_text, str):
        return None
    text = unicodedata.normalize("NFKC", user_text).strip().casefold()
    match = re.fullmatch(
        r"(?:please\s+)?(?:(?:dish\s+(?:id|idt|identity)|dish\s+number)\s*[:#-]?\s*d?\s*([0-9]{1,12})|d\s*([0-9]{1,12}))(?:\s+please)?[.!]?",
        text,
    )
    if match is None:
        return None
    return "D" + (match.group(1) or match.group(2))


def read_only_menu_request(text):
    if not isinstance(text, str):
        return False
    return re.fullmatch(
        r"(?:please\s+)?(?:show|display|see|browse|list|open)(?:\s+me)?\s+(?:the\s+)?(?:restaurant\s+)?menu(?:\s+please)?[.!?]?",
        text.strip().casefold(),
    ) is not None
