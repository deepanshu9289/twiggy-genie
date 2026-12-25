
import json
import math
import time
from app.agent_guardrails import sanitize_untrusted_text

from app.transaction_manager import (
    database_transaction
)

from app.conversation_service import (
    ConversationValidationError,
    ConversationConflictError,
    require_turn,
    require_running_turn,
    validate_integer,
    has_unresolved_tool_operations
)


# ==========================================
# APPROVED MCP TOOL NAMES
# ==========================================


TOOL_LABELS = {

    "search_restaurants": "Restaurant search",

    "get_menu": "Restaurant menu lookup",

    "add_to_cart": "Add dish to cart",

    "view_cart": "Cart lookup",

    "update_cart_quantity": "Update cart quantity",

    "remove_from_cart": "Remove cart item",

    "clear_cart": "Clear cart",

    "replace_cart_item": "Replace cart item",

    "preview_order": "Order preview",

    "place_order": "Order placement",

    "track_order": "Order tracking",

    "cancel_order": "Order cancellation",

    "get_order_history": "Order history lookup"
}


# ==========================================
# APPROVED PUBLIC RESULT FIELDS
# ==========================================


PUBLIC_RESULT_FIELDS = {

    "restaurant_id",
    "restaurant_name",
    "restaurant",
    "restaurants",

    "dish_id",
    "dish_name",
    "dish",
    "dishes",

    "menu",
    "items",
    "recommendations",

    "name",
    "city",
    "cuisine",
    "diet",

    "jain_friendly",
    "allergens",
    "spice_level",

    "rating",
    "price",
    "unit_price",
    "line_total",
    "subtotal",
    "total_price",
    "currency",

    "quantity",
    "total_quantity",
    "total_items",
    "total_results",
    "total_matches",
    "total_restaurants",
    "total_dishes",

    "prep_minutes",
    "travel_minutes",
    "eta_minutes",
    "estimated_eta_minutes",

    "distance_km",
    "estimated_road_km",

    "is_open",
    "is_empty",
    "is_valid",
    "is_available",

    "revision",
    "effective_city",
    "requires_additional_confirmation",

    "order_id",
    "order",
    "orders",
    "status",
    "order_status",
    "order_mode",

    "status_history",
    "status_events",
    "history",
    "can_cancel",

    "created_at",
    "updated_at",
    "estimate_type",
    "live_traffic"
}


MAX_PUBLIC_RESULT_LENGTH = 65536

MAX_PUBLIC_STRING_LENGTH = 300

MAX_PUBLIC_LIST_ITEMS = 20

MAX_PUBLIC_DEPTH = 8


# ==========================================
# TOOL NAME VALIDATION
# ==========================================


def validate_tool_name(tool_name):

    if (
        not isinstance(tool_name, str)
        or tool_name not in TOOL_LABELS
    ):

        raise ConversationValidationError(
            "Unapproved MCP tool."
        )

    return tool_name


# ==========================================
# PUBLIC RESULT SANITIZATION
# ==========================================


def sanitize_public_value(
    value,
    depth=0
):

    if depth > MAX_PUBLIC_DEPTH:

        return None

    if value is None:

        return None

    if type(value) is bool:

        return value

    if type(value) is int:

        return value

    if type(value) is float:

        return (
            value
            if math.isfinite(value)
            else None
        )

    if isinstance(value, str):

        return sanitize_untrusted_text(value)[:MAX_PUBLIC_STRING_LENGTH]

    if isinstance(value, list):

        return [

            sanitize_public_value(
                item,
                depth + 1
            )

            for item in value[
                :MAX_PUBLIC_LIST_ITEMS
            ]
        ]

    if isinstance(value, dict):

        return {

            key: sanitize_public_value(
                item,
                depth + 1
            )

            for key, item in value.items()

            if key in PUBLIC_RESULT_FIELDS
        }

    return None


def serialize_public_result(
    result
):

    if result is None:

        return None

    if not isinstance(result, dict):

        raise ConversationValidationError(
            "Invalid MCP result structure."
        )

    sanitized = sanitize_public_value(
        result
    )

    serialized = json.dumps(
        sanitized,
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":")
    )

    if len(serialized) > MAX_PUBLIC_RESULT_LENGTH:

        serialized = json.dumps(
            {
                "truncated": True
            },
            separators=(",", ":")
        )

    return serialized


# ==========================================
# CONVERT DATABASE EVENT TO PUBLIC RESPONSE
# ==========================================


def serialize_tool_event(row):

    return {

        "id": row["id"],

        "turn_id": row["turn_id"],

        "sequence": row["sequence"],

        "tool_name": row["tool_name"],

        "event_type": row["event_type"],

        "public_summary": row["public_summary"],

        "result": (

            json.loads(row["result_json"])

            if row["result_json"] is not None

            else None
        ),

        "duration_ms": row["duration_ms"],

        "created_at": row["created_at"]
    }


# ==========================================
# INTERNAL TOOL EVENT INSERTION
# ==========================================


def insert_tool_event(
    conn,
    turn,
    tool_name,
    event_type,
    public_summary,
    result_json=None,
    duration_ms=None
):

    next_sequence = conn.execute(
        """
        SELECT COALESCE(
            MAX(sequence),
            0
        ) + 1

        FROM agent_tool_events

        WHERE turn_id = ?
        """,
        (turn["id"],)
    ).fetchone()[0]

    cursor = conn.execute(
        """
        INSERT INTO agent_tool_events (

            turn_id,

            conversation_id,

            user_id,

            sequence,

            tool_name,

            event_type,

            public_summary,

            result_json,

            duration_ms,

            created_at
        )

        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            turn["id"],
            turn["conversation_id"],
            turn["user_id"],
            next_sequence,
            tool_name,
            event_type,
            public_summary,
            result_json,
            duration_ms,
            int(time.time())
        )
    )

    row = conn.execute(
        """
        SELECT *
        FROM agent_tool_events

        WHERE id = ?
        AND turn_id = ?
        AND user_id = ?
        """,
        (
            cursor.lastrowid,
            turn["id"],
            turn["user_id"]
        )
    ).fetchone()

    return serialize_tool_event(row)


# ==========================================
# START MCP TOOL EXECUTION
# ==========================================


def start_tool_event(
    user_id,
    conversation_id,
    turn_id,
    tool_name
):

    tool_name = validate_tool_name(
        tool_name
    )

    with database_transaction(
        write=True
    ) as conn:

        turn = require_running_turn(
            conn,
            user_id,
            conversation_id,
            turn_id
        )

        if has_unresolved_tool_operations(
            conn,
            turn_id
        ):

            raise ConversationConflictError(
                "Another MCP tool operation "
                "is already in progress."
            )

        # The preview credential is issued once per running turn, even if
        # a caller attempts to repeat a completed preview operation.
        if tool_name == "preview_order" and conn.execute(
            """
            SELECT 1 FROM agent_tool_events
            WHERE turn_id = ? AND conversation_id = ? AND user_id = ?
              AND tool_name = 'preview_order' AND event_type = 'STARTED'
            """, (turn["id"], turn["conversation_id"], turn["user_id"])
        ).fetchone() is not None:
            raise ConversationConflictError("Order preview already dispatched for this turn.")

        return insert_tool_event(
            conn,
            turn,
            tool_name,
            "STARTED",
            TOOL_LABELS[tool_name] + " started."
        )


# ==========================================
# COMPLETE OR FAIL MCP TOOL EXECUTION
# ==========================================


def finish_tool_event(
    user_id,
    conversation_id,
    turn_id,
    started_event_id,
    success,
    result=None,
    duration_ms=0
):

    started_event_id = validate_integer(
        started_event_id,
        "started event ID",
        1,
        9223372036854775807
    )

    if type(success) is not bool:

        raise ConversationValidationError(
            "Tool success status must be boolean."
        )

    duration_ms = validate_integer(
        duration_ms,
        "tool duration",
        0,
        86400000
    )

    with database_transaction(
        write=True
    ) as conn:

        # A completed external operation may
        # report its outcome after lease expiry.
        # This does not authorize any new tool call.

        turn = require_turn(
            conn,
            user_id,
            conversation_id,
            turn_id
        )

        if turn["status"] != "RUNNING":

            raise ConversationConflictError(
                "Conversation turn is no longer running."
            )

        latest = conn.execute(
            """
            SELECT *
            FROM agent_tool_events

            WHERE turn_id = ?
            AND conversation_id = ?
            AND user_id = ?

            ORDER BY sequence DESC

            LIMIT 1
            """,
            (
                turn["id"],
                turn["conversation_id"],
                turn["user_id"]
            )
        ).fetchone()

        if (

            latest is None

            or latest["id"] != started_event_id

            or latest["event_type"] != "STARTED"
        ):

            raise ConversationConflictError(
                "Tool operation was already resolved "
                "or does not match the active event."
            )

        tool_name = validate_tool_name(
            latest["tool_name"]
        )

        event_type = (
            "SUCCEEDED"
            if success
            else "FAILED"
        )

        summary = (

            TOOL_LABELS[tool_name] + " completed."

            if success

            else TOOL_LABELS[tool_name] + " failed."
        )

        result_json = (

            serialize_public_result(result)

            if success

            else None
        )

        return insert_tool_event(
            conn,
            turn,
            tool_name,
            event_type,
            summary,
            result_json,
            duration_ms
        )


# ==========================================
# RECORD SAFETY-BLOCKED TOOL REQUEST
# ==========================================


def block_tool_event(
    user_id,
    conversation_id,
    turn_id,
    tool_name
):

    tool_name = validate_tool_name(
        tool_name
    )

    with database_transaction(
        write=True
    ) as conn:

        turn = require_running_turn(
            conn,
            user_id,
            conversation_id,
            turn_id
        )

        if has_unresolved_tool_operations(
            conn,
            turn_id
        ):

            raise ConversationConflictError(
                "Resolve the existing tool operation first."
            )

        return insert_tool_event(
            conn,
            turn,
            tool_name,
            "BLOCKED",
            (
                TOOL_LABELS[tool_name]
                + " blocked by safety policy."
            )
        )


# ==========================================
# RETRIEVE CUSTOMER TOOL ACTIVITY
# ==========================================


def list_tool_events(
    user_id,
    conversation_id,
    turn_id,
    limit=100,
    after_sequence=0
):

    limit = validate_integer(
        limit,
        "event limit",
        1,
        200
    )

    after_sequence = validate_integer(
        after_sequence,
        "event sequence",
        0,
        1000000000
    )

    with database_transaction() as conn:

        turn = require_turn(
            conn,
            user_id,
            conversation_id,
            turn_id
        )

        rows = conn.execute(
            """
            SELECT *
            FROM agent_tool_events

            WHERE turn_id = ?

            AND conversation_id = ?

            AND user_id = ?

            AND sequence > ?

            ORDER BY sequence ASC

            LIMIT ?
            """,
            (
                turn["id"],
                turn["conversation_id"],
                turn["user_id"],
                after_sequence,
                limit
            )
        ).fetchall()

        return [
            serialize_tool_event(row)
            for row in rows
        ]
