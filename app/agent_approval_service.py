
import time

from uuid import uuid4
from dataclasses import dataclass

from app.transaction_manager import (
    database_transaction
)

from app.conversation_service import (
    require_conversation,
    require_turn,
    require_running_turn
)

from app.agent_action_policy import (
    CART_ACTIONS,
    OperationSpec,
    normalize_action_proposal,
    make_place_order_operation,
    classify_customer_approval
)


APPROVAL_TTL_SECONDS = 300


class AgentApprovalError(Exception):
    pass


class AgentApprovalConflictError(
    AgentApprovalError
):
    pass


# ==========================================
# INTERNAL APPROVAL CLAIM
# ==========================================


@dataclass(frozen=True)
class ApprovalClaim:

    approval_id: str

    operation: OperationSpec

    approval_kind: str

    cart_revision: int | None

    expires_at: int


# ==========================================
# OPERATION REVALIDATION
# ==========================================


def validate_operation(operation):

    if not isinstance(
        operation,
        OperationSpec
    ):

        raise AgentApprovalError(
            "Invalid approval operation."
        )

    name = operation.tool_name

    arguments = operation.arguments

    if name == "place_order":

        if (

            set(arguments)
            != {"confirmation_id", "confirm"}

            or arguments["confirm"] is not True
        ):

            raise AgentApprovalError(
                "Invalid order confirmation operation."
            )

        expected = make_place_order_operation(

            arguments["confirmation_id"]
        )

    elif name == "clear_cart":

        expected = normalize_action_proposal(

            name,

            {}
        )

    else:

        expected = normalize_action_proposal(

            name,

            arguments
        )

    if operation != expected:

        raise AgentApprovalError(
            "Commerce operation was modified."
        )


# ==========================================
# DATABASE ROW STATUS
# ==========================================


def get_turn_status(turn):

    fields = [

        field

        for field in (

            "status",

            "turn_status",

            "turn_state",

            "state"
        )

        if field in turn.keys()
    ]

    if len(fields) != 1:

        raise AgentApprovalError(
            "Unexpected conversation turn schema."
        )

    return turn[fields[0]]


# ==========================================
# PUBLIC APPROVAL INFORMATION
# ==========================================


def public_approval(row):

    return {

        "id": row["id"],

        "tool_name": row["tool_name"],

        "approval_kind": row["approval_kind"],

        "state": row["state"],

        "proposal_text": row["proposal_text"],

        "created_at": row["created_at"],

        "expires_at": row["expires_at"]
    }


def get_approval(
    user_id,
    conversation_id,
    approval_id
):

    with database_transaction() as conn:

        conversation = require_conversation(

            conn,

            user_id,

            conversation_id
        )

        row = conn.execute(
            """
            SELECT *
            FROM agent_action_approvals

            WHERE id = ?
            AND user_id = ?
            AND conversation_id = ?
            """,

            (

                approval_id,

                conversation["user_id"],

                conversation["id"]
            )
        ).fetchone()

        if row is None:

            raise AgentApprovalError(
                "Approval not found."
            )

        return public_approval(row)


# ==========================================
# CREATE PENDING APPROVAL
# ==========================================


def create_pending_approval(

    user_id,

    conversation_id,

    turn_id,

    operation,

    proposal_text,

    approval_kind="ACTION",

    cart_revision=None,

    expires_at=None
):

    validate_operation(operation)

    if (

        not isinstance(proposal_text, str)

        or not proposal_text.strip()

        or len(proposal_text) > 16000
    ):

        raise AgentApprovalError(
            "Invalid customer approval message."
        )

    if operation.tool_name == "place_order":

        if operation.arguments["confirmation_id"] in proposal_text:

            raise AgentApprovalError(
                "Confirmation credentials cannot appear "
                "in customer-facing approval messages."
            )

        if approval_kind not in (

            "ORDER",

            "HIGH_VALUE_ORDER"
        ):

            raise AgentApprovalError(
                "Order requires an order approval stage."
            )

    elif approval_kind != "ACTION":

        raise AgentApprovalError(
            "Invalid commerce approval kind."
        )

    if cart_revision is not None:

        if (

            isinstance(cart_revision, bool)

            or not isinstance(cart_revision, int)

            or cart_revision < 0
        ):

            raise AgentApprovalError(
                "Invalid cart revision."
            )

    if (

        operation.tool_name in CART_ACTIONS

        and cart_revision is None
    ):

        raise AgentApprovalError(
            "Cart revision is required."
        )

    now = int(time.time())

    if expires_at is None:

        expiration = now + APPROVAL_TTL_SECONDS

    else:

        if (

            isinstance(expires_at, bool)

            or not isinstance(expires_at, int)

            or expires_at <= now
        ):

            raise AgentApprovalError(
                "Approval has already expired."
            )

        expiration = min(

            expires_at,

            now + APPROVAL_TTL_SECONDS
        )

    approval_id = str(uuid4())

    with database_transaction(
        write=True
    ) as conn:

        turn = require_running_turn(

            conn,

            user_id,

            conversation_id,

            turn_id
        )

        user_id = turn["user_id"]

        conversation_id = turn["conversation_id"]

        turn_id = turn["id"]

        now = int(time.time())

        if expiration <= now:

            raise AgentApprovalError(
                "Approval has already expired."
            )

        existing = conn.execute(
            """
            SELECT id
            FROM agent_action_approvals
            WHERE proposal_turn_id = ?
            """,
            (turn_id,)
        ).fetchone()

        if existing is not None:

            raise AgentApprovalConflictError(
                "This turn already proposed an operation."
            )

        unresolved = conn.execute(
            """
            SELECT id
            FROM agent_action_approvals

            WHERE user_id = ?
            AND conversation_id = ?
            AND state IN ('CLAIMED', 'UNKNOWN')

            LIMIT 1
            """,

            (

                user_id,

                conversation_id
            )
        ).fetchone()

        if unresolved is not None:

            raise AgentApprovalConflictError(
                "A previous approval outcome "
                "requires verification."
            )

        conn.execute(
            """
            UPDATE agent_action_approvals

            SET state = 'EXPIRED',
                resolved_at = ?

            WHERE user_id = ?
            AND conversation_id = ?
            AND state = 'PENDING'
            AND expires_at <= ?
            """,

            (

                now,

                user_id,

                conversation_id,

                now
            )
        )

        conn.execute(
            """
            UPDATE agent_action_approvals

            SET state = 'SUPERSEDED',
                resolved_at = ?

            WHERE user_id = ?
            AND conversation_id = ?
            AND state = 'PENDING'
            """,

            (

                now,

                user_id,

                conversation_id
            )
        )

        conn.execute(
            """
            INSERT INTO agent_action_approvals (

                id,

                user_id,

                conversation_id,

                proposal_turn_id,

                tool_name,

                arguments_json,

                approval_kind,

                proposal_text,

                cart_revision,

                state,

                created_at,

                expires_at

            )

            VALUES (
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, 'PENDING', ?, ?
            )
            """,

            (

                approval_id,

                user_id,

                conversation_id,

                turn_id,

                operation.tool_name,

                operation.arguments_json,

                approval_kind,

                proposal_text,

                cart_revision,

                now,

                expiration
            )
        )

        row = conn.execute(
            """
            SELECT *
            FROM agent_action_approvals
            WHERE id = ?
            """,
            (approval_id,)
        ).fetchone()

        return public_approval(row)


# ==========================================
# RESOLVE UNCLAIMED APPROVAL
# ==========================================


def resolve_pending(
    conn,
    approval_id,
    state,
    now
):

    if state not in (

        "REJECTED",

        "EXPIRED",

        "SUPERSEDED"
    ):

        raise AgentApprovalError(
            "Invalid pending approval outcome."
        )

    cursor = conn.execute(
        """
        UPDATE agent_action_approvals

        SET state = ?,
            resolved_at = ?

        WHERE id = ?
        AND state = 'PENDING'
        """,

        (

            state,

            now,

            approval_id
        )
    )

    if cursor.rowcount != 1:

        raise AgentApprovalConflictError(
            "Approval state changed."
        )

    return {

        "status": state,

        "approval_id": approval_id
    }


# ==========================================
# ATOMIC CUSTOMER APPROVAL CLAIM
# ==========================================


def claim_pending_approval(

    user_id,

    conversation_id,

    turn_id
):

    now = int(time.time())

    with database_transaction(
        write=True
    ) as conn:

        current = require_running_turn(

            conn,

            user_id,

            conversation_id,

            turn_id
        )

        user_id = current["user_id"]

        conversation_id = (
            current["conversation_id"]
        )

        turn_id = current["id"]

        already_claimed = conn.execute(
            """
            SELECT id
            FROM agent_action_approvals
            WHERE approval_turn_id = ?
            """,
            (turn_id,)
        ).fetchone()

        if already_claimed is not None:

            return {

                "status": "ALREADY_CLAIMED",

                "approval_id": (
                    already_claimed["id"]
                )
            }

        pending = conn.execute(
            """
            SELECT *
            FROM agent_action_approvals

            WHERE user_id = ?
            AND conversation_id = ?
            AND state = 'PENDING'
            """,

            (

                user_id,

                conversation_id
            )
        ).fetchone()

        if pending is None:

            return {"status": "NONE"}

        approval_id = pending["id"]
        now = int(time.time())

        if pending["expires_at"] <= now:

            return resolve_pending(

                conn,

                approval_id,

                "EXPIRED",

                now
            )

        proposal = require_turn(

            conn,

            user_id,

            conversation_id,

            pending["proposal_turn_id"]
        )

        # Approval is valid only for the exact
        # recorded customer-facing message.

        if (

            get_turn_status(proposal)
                != "COMPLETED"

            or proposal["assistant_text"]
                != pending["proposal_text"]

            or current["position"]
                != proposal["position"] + 1
        ):

            return resolve_pending(

                conn,

                approval_id,

                "SUPERSEDED",

                now
            )

        # Read the actual persisted customer text.
        # The model cannot supply an approval flag.

        decision = classify_customer_approval(

            current["user_text"]
        )

        # Only explicit, action-specific affirmative language is accepted.
        # Misspellings and generic conversational acknowledgements never authorize.
        if decision == "AMBIGUOUS" and pending["tool_name"] == "add_to_cart":
            text = " ".join(current["user_text"].casefold().strip().rstrip(".!").split())
            if text in {"yes add it", "yes, add it", "yes add this", "yes, add this",
                        "yes add it please", "yes, add it please"}:
                decision = "APPROVE"

        if decision == "REJECT":

            return resolve_pending(

                conn,

                approval_id,

                "REJECTED",

                now
            )

        if decision != "APPROVE":

            return resolve_pending(

                conn,

                approval_id,

                "SUPERSEDED",

                now
            )

        operation = OperationSpec(

            tool_name=pending["tool_name"],

            arguments_json=pending["arguments_json"]
        )

        validate_operation(operation)

        cursor = conn.execute(
            """
            UPDATE agent_action_approvals

            SET state = 'CLAIMED',

                approval_turn_id = ?,

                claimed_at = ?

            WHERE id = ?

            AND state = 'PENDING'

            AND expires_at > ?
            """,

            (

                turn_id,

                now,

                approval_id,

                now
            )
        )

        if cursor.rowcount != 1:

            raise AgentApprovalConflictError(
                "Approval has already been claimed."
            )

        return {

            "status": "CLAIMED",

            "claim": ApprovalClaim(

                approval_id=approval_id,

                operation=operation,

                approval_kind=(
                    pending["approval_kind"]
                ),

                cart_revision=(
                    pending["cart_revision"]
                ),

                expires_at=pending["expires_at"]
            )
        }


# ==========================================
# RECORD VERIFIED EXECUTION OUTCOME
# ==========================================


def finish_claimed_approval(

    user_id,

    conversation_id,

    turn_id,

    approval_id,

    outcome
):

    if outcome not in (

        "SUCCEEDED",

        "FAILED",

        "UNKNOWN"
    ):

        raise AgentApprovalError(
            "Invalid approval execution outcome."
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

        row = conn.execute(
            """
            SELECT *
            FROM agent_action_approvals

            WHERE id = ?

            AND user_id = ?

            AND conversation_id = ?

            AND approval_turn_id = ?

            AND state = 'CLAIMED'
            """,

            (

                approval_id,

                turn["user_id"],

                turn["conversation_id"],

                turn["id"]
            )
        ).fetchone()

        if row is None:

            raise AgentApprovalConflictError(
                "No matching claimed approval."
            )

        events = conn.execute(
            """
            SELECT event_type
            FROM agent_tool_events

            WHERE user_id = ?
            AND conversation_id = ?
            AND turn_id = ?
            AND tool_name = ?
            """,

            (

                turn["user_id"],

                turn["conversation_id"],

                turn["id"],

                row["tool_name"]
            )
        ).fetchall()

        types = [

            event["event_type"]

            for event in events
        ]

        started = types.count("STARTED")

        succeeded = types.count("SUCCEEDED")

        failed = types.count("FAILED")

        if outcome == "SUCCEEDED":

            if (

                started != 1

                or succeeded != 1

                or failed != 0
            ):

                raise AgentApprovalConflictError(
                    "Verified tool success is required."
                )

        if outcome == "FAILED":

            if (

                succeeded != 0

                or started != failed
            ):

                raise AgentApprovalConflictError(
                    "Tool outcome is not confirmed."
                )

        cursor = conn.execute(
            """
            UPDATE agent_action_approvals

            SET state = ?,

                resolved_at = ?

            WHERE id = ?

            AND state = 'CLAIMED'
            """,

            (

                outcome,

                int(time.time()),

                approval_id
            )
        )

        if cursor.rowcount != 1:

            raise AgentApprovalConflictError(
                "Approval outcome already recorded."
            )

        updated = conn.execute(
            """
            SELECT *
            FROM agent_action_approvals
            WHERE id = ?
            """,
            (approval_id,)
        ).fetchone()

        return public_approval(updated)
