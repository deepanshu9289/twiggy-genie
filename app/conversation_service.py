
import re
import time

from uuid import UUID, uuid4

from app.transaction_manager import (
    database_transaction
)

from app.profile_service import (
    ensure_active_profile_customer
)


# ==========================================
# CONVERSATION CONFIGURATION
# ==========================================


DEFAULT_LEASE_SECONDS = 300

MAX_USER_MESSAGE_LENGTH = 4000

MAX_ASSISTANT_MESSAGE_LENGTH = 16000

MAX_CONVERSATION_TITLE_LENGTH = 120


# ==========================================
# CONVERSATION ERRORS
# ==========================================


class ConversationError(Exception):

    pass


class ConversationValidationError(
    ConversationError
):

    pass


class ConversationNotFoundError(
    ConversationError
):

    pass


class ConversationConflictError(
    ConversationError
):

    pass


class ConversationLeaseError(
    ConversationConflictError
):

    pass


# ==========================================
# VALIDATION HELPERS
# ==========================================


def validate_uuid(value, name):

    if not isinstance(value, str):

        raise ConversationValidationError(
            f"Invalid {name}."
        )

    try:

        parsed = str(UUID(value))

    except (
        ValueError,
        AttributeError
    ) as error:

        raise ConversationValidationError(
            f"Invalid {name}."
        ) from error

    if parsed != value:

        raise ConversationValidationError(
            f"Invalid {name}."
        )

    return parsed


def validate_text(
    value,
    name,
    maximum
):

    if not isinstance(value, str):

        raise ConversationValidationError(
            f"{name} must be text."
        )

    value = value.strip()

    if not 1 <= len(value) <= maximum:

        raise ConversationValidationError(
            f"{name} must contain "
            f"1 to {maximum} characters."
        )

    if any(

        ord(character) < 32

        and character not in (
            "\n",
            "\r",
            "\t"
        )

        for character in value
    ):

        raise ConversationValidationError(
            f"{name} contains invalid characters."
        )

    return value


def validate_integer(
    value,
    name,
    minimum,
    maximum
):

    if (
        type(value) is not int
        or not minimum <= value <= maximum
    ):

        raise ConversationValidationError(
            f"Invalid {name}."
        )

    return value


def validate_request_id(value):

    if (
        not isinstance(value, str)

        or not re.fullmatch(
            r"[A-Za-z0-9._:-]{1,128}",
            value
        )
    ):

        raise ConversationValidationError(
            "Invalid client request ID."
        )

    return value


# ==========================================
# OWNERSHIP VERIFICATION
# ==========================================


def require_conversation(
    conn,
    user_id,
    conversation_id
):

    user_id = ensure_active_profile_customer(
        conn,
        user_id
    )

    conversation_id = validate_uuid(
        conversation_id,
        "conversation ID"
    )

    row = conn.execute(
        """
        SELECT *
        FROM agent_conversations
        WHERE id = ?
        AND user_id = ?
        """,
        (
            conversation_id,
            user_id
        )
    ).fetchone()

    if row is None:

        raise ConversationNotFoundError(
            "Conversation not found."
        )

    return dict(row)


def require_turn(
    conn,
    user_id,
    conversation_id,
    turn_id
):

    conversation = require_conversation(
        conn,
        user_id,
        conversation_id
    )

    turn_id = validate_uuid(
        turn_id,
        "turn ID"
    )

    row = conn.execute(
        """
        SELECT *
        FROM agent_turns
        WHERE id = ?
        AND conversation_id = ?
        AND user_id = ?
        """,
        (
            turn_id,
            conversation["id"],
            conversation["user_id"]
        )
    ).fetchone()

    if row is None:

        raise ConversationNotFoundError(
            "Conversation turn not found."
        )

    return dict(row)


# ==========================================
# CREATE CONVERSATION
# ==========================================


def create_conversation(
    user_id,
    title="New conversation"
):

    title = validate_text(
        title,
        "Conversation title",
        MAX_CONVERSATION_TITLE_LENGTH
    )

    conversation_id = str(uuid4())

    now = int(time.time())

    with database_transaction(
        write=True
    ) as conn:

        user_id = ensure_active_profile_customer(
            conn,
            user_id
        )

        conn.execute(
            """
            INSERT INTO agent_conversations (
                id,
                user_id,
                title,
                revision,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, 0, ?, ?)
            """,
            (
                conversation_id,
                user_id,
                title,
                now,
                now
            )
        )

        return require_conversation(
            conn,
            user_id,
            conversation_id
        )


# ==========================================
# LIST CUSTOMER CONVERSATIONS
# ==========================================


def list_conversations(
    user_id,
    limit=50,
    offset=0
):

    limit = validate_integer(
        limit,
        "limit",
        1,
        100
    )

    offset = validate_integer(
        offset,
        "offset",
        0,
        1000000
    )

    with database_transaction() as conn:

        user_id = ensure_active_profile_customer(
            conn,
            user_id
        )

        rows = conn.execute(
            """
            SELECT *
            FROM agent_conversations

            WHERE user_id = ?

            ORDER BY
                updated_at DESC,
                id DESC

            LIMIT ?
            OFFSET ?
            """,
            (
                user_id,
                limit,
                offset
            )
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]


# ==========================================
# RETRIEVE CONVERSATION
# ==========================================


def get_conversation(
    user_id,
    conversation_id
):

    with database_transaction() as conn:

        return require_conversation(
            conn,
            user_id,
            conversation_id
        )


# ==========================================
# RETRIEVE CONVERSATION HISTORY
# ==========================================


def get_conversation_history(
    user_id,
    conversation_id,
    limit=50
):

    limit = validate_integer(
        limit,
        "history limit",
        1,
        100
    )

    with database_transaction() as conn:

        conversation = require_conversation(
            conn,
            user_id,
            conversation_id
        )

        rows = conn.execute(
            """
            SELECT *
            FROM agent_turns

            WHERE conversation_id = ?
            AND user_id = ?

            ORDER BY position DESC

            LIMIT ?
            """,
            (
                conversation["id"],
                conversation["user_id"],
                limit
            )
        ).fetchall()

        return {
            "conversation": conversation,
            "turns": [
                dict(row)
                for row in reversed(rows)
            ]
        }


# ==========================================
# RENAME CONVERSATION
# ==========================================


def rename_conversation(
    user_id,
    conversation_id,
    title
):

    title = validate_text(
        title,
        "Conversation title",
        MAX_CONVERSATION_TITLE_LENGTH
    )

    now = int(time.time())

    with database_transaction(
        write=True
    ) as conn:

        conversation = require_conversation(
            conn,
            user_id,
            conversation_id
        )

        conn.execute(
            """
            UPDATE agent_conversations

            SET title = ?,

                updated_at = MAX(
                    updated_at,
                    ?
                )

            WHERE id = ?
            AND user_id = ?
            """,
            (
                title,
                now,
                conversation["id"],
                conversation["user_id"]
            )
        )

        return require_conversation(
            conn,
            user_id,
            conversation_id
        )


# ==========================================
# DELETE CONVERSATION
# ==========================================


def delete_conversation(
    user_id,
    conversation_id
):

    with database_transaction(
        write=True
    ) as conn:

        conversation = require_conversation(
            conn,
            user_id,
            conversation_id
        )

        active_turn = conn.execute(
            """
            SELECT id
            FROM agent_turns

            WHERE conversation_id = ?
            AND user_id = ?
            AND status = 'RUNNING'
            """,
            (
                conversation["id"],
                conversation["user_id"]
            )
        ).fetchone()

        if active_turn is not None:

            raise ConversationConflictError(
                "Cannot delete a conversation "
                "while a turn is running."
            )

        # Never erase the evidence of an uncertain commerce action. The
        # approval table is optional in early service-level test fixtures.
        has_approvals = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='agent_action_approvals'"
        ).fetchone()
        if has_approvals and conn.execute(
            """SELECT 1 FROM agent_action_approvals
               WHERE conversation_id=? AND user_id=?
               AND state IN ('CLAIMED','UNKNOWN') LIMIT 1""",
            (conversation["id"], conversation["user_id"])
        ).fetchone():
            raise ConversationConflictError(
                "Resolve the uncertain commerce action before deleting this conversation."
            )

        conn.execute(
            """
            DELETE FROM agent_conversations

            WHERE id = ?
            AND user_id = ?
            """,
            (
                conversation["id"],
                conversation["user_id"]
            )
        )

        return {
            "deleted": True,
            "conversation_id": conversation["id"]
        }


# ==========================================
# BEGIN CONVERSATION TURN
# ==========================================


def begin_turn(
    user_id,
    conversation_id,
    user_text,
    client_request_id,
    lease_seconds=DEFAULT_LEASE_SECONDS
):

    user_text = validate_text(
        user_text,
        "User message",
        MAX_USER_MESSAGE_LENGTH
    )

    client_request_id = validate_request_id(
        client_request_id
    )

    lease_seconds = validate_integer(
        lease_seconds,
        "lease duration",
        30,
        1800
    )

    with database_transaction(
        write=True
    ) as conn:

        conversation = require_conversation(
            conn,
            user_id,
            conversation_id
        )

        user_id = conversation["user_id"]

        # Prevent duplicate execution of requests.

        existing = conn.execute(
            """
            SELECT *
            FROM agent_turns

            WHERE conversation_id = ?
            AND user_id = ?
            AND client_request_id = ?
            """,
            (
                conversation_id,
                user_id,
                client_request_id
            )
        ).fetchone()

        if existing is not None:

            if existing["user_text"] != user_text:

                raise ConversationConflictError(
                    "Request ID was previously used "
                    "with a different message."
                )

            return {
                "created": False,
                "turn": dict(existing)
            }

        # Prevent overlapping agent operations.

        active_turn = conn.execute(
            """
            SELECT id
            FROM agent_turns

            WHERE conversation_id = ?
            AND user_id = ?
            AND status = 'RUNNING'
            """,
            (
                conversation_id,
                user_id
            )
        ).fetchone()

        if active_turn is not None:

            raise ConversationConflictError(
                "Another conversation turn "
                "is already running."
            )

        now = int(time.time())

        turn_id = str(uuid4())

        position = conversation["revision"] + 1

        conn.execute(
            """
            INSERT INTO agent_turns (
                id,
                conversation_id,
                user_id,
                client_request_id,
                position,
                status,
                user_text,
                created_at,
                lease_expires_at
            )
            VALUES (
                ?, ?, ?, ?, ?,
                'RUNNING',
                ?, ?, ?
            )
            """,
            (
                turn_id,
                conversation_id,
                user_id,
                client_request_id,
                position,
                user_text,
                now,
                now + lease_seconds
            )
        )

        updated = conn.execute(
            """
            UPDATE agent_conversations

            SET revision = revision + 1,

                updated_at = MAX(
                    updated_at,
                    ?
                )

            WHERE id = ?
            AND user_id = ?
            AND revision = ?
            """,
            (
                now,
                conversation_id,
                user_id,
                conversation["revision"]
            )
        )

        if updated.rowcount != 1:

            raise ConversationConflictError(
                "Conversation revision changed."
            )

        return {
            "created": True,
            "turn": require_turn(
                conn,
                user_id,
                conversation_id,
                turn_id
            )
        }


# ==========================================
# VERIFY ACTIVE TURN LEASE
# ==========================================


def require_running_turn(
    conn,
    user_id,
    conversation_id,
    turn_id
):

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

    now = int(time.time())

    if turn["lease_expires_at"] <= now:

        raise ConversationLeaseError(
            "Conversation turn lease expired."
        )

    return turn


def get_running_turn(
    user_id,
    conversation_id,
    turn_id
):

    with database_transaction() as conn:

        return require_running_turn(
            conn,
            user_id,
            conversation_id,
            turn_id
        )


# ==========================================
# RENEW TURN LEASE
# ==========================================


def renew_turn_lease(
    user_id,
    conversation_id,
    turn_id,
    lease_seconds=DEFAULT_LEASE_SECONDS
):

    lease_seconds = validate_integer(
        lease_seconds,
        "lease duration",
        30,
        1800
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

        now = int(time.time())

        conn.execute(
            """
            UPDATE agent_turns

            SET lease_expires_at = MAX(
                lease_expires_at,
                ?
            )

            WHERE id = ?
            AND conversation_id = ?
            AND user_id = ?
            AND status = 'RUNNING'
            """,
            (
                now + lease_seconds,
                turn["id"],
                turn["conversation_id"],
                turn["user_id"]
            )
        )

        return require_turn(
            conn,
            user_id,
            conversation_id,
            turn_id
        )


# ==========================================
# CHECK UNRESOLVED TOOL OPERATIONS
# ==========================================


def has_unresolved_tool_operations(
    conn,
    turn_id
):

    row = conn.execute(
        """
        SELECT tool_name
        FROM agent_tool_events

        WHERE turn_id = ?

        GROUP BY tool_name

        HAVING

            SUM(
                CASE
                    WHEN event_type = 'STARTED'
                    THEN 1
                    ELSE 0
                END
            )

            >

            SUM(
                CASE
                    WHEN event_type IN (
                        'SUCCEEDED',
                        'FAILED'
                    )
                    THEN 1
                    ELSE 0
                END
            )

        LIMIT 1
        """,
        (turn_id,)
    ).fetchone()

    return row is not None


# ==========================================
# COMPLETE CONVERSATION TURN
# ==========================================


def complete_turn(
    user_id,
    conversation_id,
    turn_id,
    assistant_text,
    provider,
    model,
    input_tokens=0,
    output_tokens=0,
    latency_ms=0
):

    assistant_text = validate_text(
        assistant_text,
        "Assistant response",
        MAX_ASSISTANT_MESSAGE_LENGTH
    )

    provider = validate_text(
        provider,
        "AI provider",
        64
    )

    model = validate_text(
        model,
        "AI model",
        128
    )

    input_tokens = validate_integer(
        input_tokens,
        "input tokens",
        0,
        10000000
    )

    output_tokens = validate_integer(
        output_tokens,
        "output tokens",
        0,
        10000000
    )

    latency_ms = validate_integer(
        latency_ms,
        "latency",
        0,
        86400000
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
                "Cannot complete a turn with "
                "unresolved tool operations."
            )

        now = max(
            int(time.time()),
            turn["created_at"]
        )

        conn.execute(
            """
            UPDATE agent_turns

            SET status = 'COMPLETED',

                assistant_text = ?,

                provider = ?,

                model = ?,

                input_tokens = ?,

                output_tokens = ?,

                latency_ms = ?,

                finished_at = ?,

                lease_expires_at = NULL

            WHERE id = ?
            AND conversation_id = ?
            AND user_id = ?
            AND status = 'RUNNING'
            """,
            (
                assistant_text,
                provider,
                model,
                input_tokens,
                output_tokens,
                latency_ms,
                now,
                turn_id,
                conversation_id,
                turn["user_id"]
            )
        )

        conn.execute(
            """
            UPDATE agent_conversations

            SET updated_at = MAX(
                updated_at,
                ?
            )

            WHERE id = ?
            AND user_id = ?
            """,
            (
                now,
                conversation_id,
                turn["user_id"]
            )
        )

        return require_turn(
            conn,
            user_id,
            conversation_id,
            turn_id
        )


# ==========================================
# INTERNAL FAILED TURN UPDATE
# ==========================================


def finish_failed_turn(
    conn,
    turn,
    failure_code
):

    now = max(
        int(time.time()),
        turn["created_at"]
    )

    conn.execute(
        """
        UPDATE agent_turns

        SET status = 'FAILED',

            failure_code = ?,

            finished_at = ?,

            lease_expires_at = NULL

        WHERE id = ?
        AND conversation_id = ?
        AND user_id = ?
        AND status = 'RUNNING'
        """,
        (
            failure_code,
            now,
            turn["id"],
            turn["conversation_id"],
            turn["user_id"]
        )
    )

    conn.execute(
        """
        UPDATE agent_conversations

        SET updated_at = MAX(
            updated_at,
            ?
        )

        WHERE id = ?
        AND user_id = ?
        """,
        (
            now,
            turn["conversation_id"],
            turn["user_id"]
        )
    )

    return require_turn(
        conn,
        turn["user_id"],
        turn["conversation_id"],
        turn["id"]
    )


# ==========================================
# FAIL CONVERSATION TURN
# ==========================================


def fail_turn(
    user_id,
    conversation_id,
    turn_id,
    failure_code="INTERNAL_ERROR"
):

    if (
        not isinstance(failure_code, str)

        or not re.fullmatch(
            r"[A-Z][A-Z0-9_]{0,63}",
            failure_code
        )
    ):

        raise ConversationValidationError(
            "Invalid turn failure code."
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
                "Tool operation outcome must be "
                "verified before closing this turn."
            )

        return finish_failed_turn(
            conn,
            turn,
            failure_code
        )


# ==========================================
# RECOVER EXPIRED CONVERSATION TURN
# ==========================================


def recover_expired_turn(
    user_id,
    conversation_id,
    turn_id
):

    with database_transaction(
        write=True
    ) as conn:

        turn = require_turn(
            conn,
            user_id,
            conversation_id,
            turn_id
        )

        if turn["status"] != "RUNNING":

            return turn

        if turn["lease_expires_at"] > int(time.time()):

            raise ConversationConflictError(
                "Conversation turn is still active."
            )

        # Never automatically replay or discard
        # an unresolved commerce operation.

        if has_unresolved_tool_operations(
            conn,
            turn_id
        ):

            raise ConversationConflictError(
                "Unresolved tool operation requires "
                "reconciliation before recovery."
            )

        return finish_failed_turn(
            conn,
            turn,
            "TURN_LEASE_EXPIRED"
        )
