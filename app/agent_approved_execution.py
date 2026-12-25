
import asyncio
import time

from dataclasses import dataclass

from app.transaction_manager import (
    database_transaction
)

from app.conversation_service import (
    require_running_turn
)

from app.agent_action_policy import (

    CART_ACTIONS,

    OperationSpec,

    make_operation,

    ExactActionAuthorization
)

from app.agent_approval_service import (

    AgentApprovalError,

    AgentApprovalConflictError,

    validate_operation,

    get_approval,

    finish_claimed_approval
)

from app.agent_mcp_client import (

    READ_ONLY_TOOLS,

    AgentMCPAuthorizationError,

    AgentMCPValidationError,

    AgentMCPExecutionError,

    open_agent_mcp_session,

    execute_conversation_tool
)


# ==========================================
# DURABLE DISPATCH RESERVATION
# ==========================================


@dataclass(frozen=True)
class DispatchReservation:

    approval_id: str

    user_id: str

    conversation_id: str

    turn_id: str

    operation: OperationSpec

    expected_revision: int

    expires_at: int


def reserve_cart_dispatch(

    user_id,

    conversation_id,

    turn_id,

    approval_id
):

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

        conversation_id = current["conversation_id"]

        turn_id = current["id"]

        approval = conn.execute(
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

                user_id,

                conversation_id,

                turn_id
            )
        ).fetchone()

        if approval is None:

            raise AgentApprovalConflictError(

                "No matching claimed cart approval."
            )

        if (

            approval["tool_name"] not in CART_ACTIONS

            or approval["approval_kind"] != "ACTION"
        ):

            raise AgentApprovalError(

                "This approval is not a cart action."
            )

        existing = conn.execute(
            """
            SELECT approval_id

            FROM agent_action_dispatches

            WHERE approval_id = ?
            """,

            (approval_id,)
        ).fetchone()

        if existing is not None:

            raise AgentApprovalConflictError(

                "This approval already has a "
                "dispatch reservation."
            )

        operation = OperationSpec(

            tool_name=approval["tool_name"],

            arguments_json=approval["arguments_json"]
        )

        validate_operation(operation)

        revision = approval["cart_revision"]

        if (

            type(revision) is not int

            or revision < 0
        ):

            raise AgentApprovalError(

                "Approved cart revision is invalid."
            )

        now = int(time.time())

        if approval["expires_at"] <= now:

            conn.execute(
                """
                UPDATE agent_action_approvals

                SET state = 'FAILED',

                    resolved_at = ?

                WHERE id = ?

                AND state = 'CLAIMED'
                """,

                (

                    now,

                    approval_id
                )
            )

            return None

        # Reserve before opening the network
        # session or allowing any mutation.

        conn.execute(
            """
            INSERT INTO agent_action_dispatches (

                approval_id,

                reserved_at
            )

            VALUES (?, ?)
            """,

            (

                approval_id,

                now
            )
        )

        return DispatchReservation(

            approval_id=approval_id,

            user_id=user_id,

            conversation_id=conversation_id,

            turn_id=turn_id,

            operation=operation,

            expected_revision=revision,

            expires_at=approval["expires_at"]
        )


# ==========================================
# SERVER-OWNED TRANSPORT ARGUMENTS
# ==========================================


def build_guarded_cart_operation(
    reservation
):

    if not isinstance(

        reservation,

        DispatchReservation
    ):

        raise AgentApprovalError(

            "Invalid dispatch reservation."
        )

    arguments = reservation.operation.arguments

    if "expected_revision" in arguments:

        raise AgentApprovalError(

            "Unexpected revision override."
        )

    # The model and frontend cannot choose
    # the revision used by the mutation.

    arguments["expected_revision"] = (

        reservation.expected_revision
    )

    return make_operation(

        reservation.operation.tool_name,

        arguments
    )


# ==========================================
# EXPIRING EXACT MCP AUTHORIZATION
# ==========================================


def build_dispatch_authorization(

    reservation,

    operation
):

    policy = ExactActionAuthorization(

        operation
    )

    def authorize(
        tool_name,
        arguments
    ):

        if tool_name not in READ_ONLY_TOOLS:

            if (

                int(time.time())

                >= reservation.expires_at
            ):

                raise AgentMCPAuthorizationError(

                    "Customer approval has expired."
                )

        # Raises an exception if the write
        # does not match the exact permission.

        policy(

            tool_name,

            arguments
        )

    return authorize


# ==========================================
# VERIFIED APPROVAL FINALIZATION
# ==========================================


async def finalize_dispatch(

    reservation,

    outcome,

    reason,

    cart=None
):

    approval = await asyncio.to_thread(

        finish_claimed_approval,

        reservation.user_id,

        reservation.conversation_id,

        reservation.turn_id,

        reservation.approval_id,

        outcome
    )

    return {

        "status": outcome,

        "reason": reason,

        "approval": approval,

        "cart": (

            cart

            if outcome == "SUCCEEDED"

            else None
        )
    }


# ==========================================
# REAL AUTHENTICATED CART EXECUTION
# ==========================================


async def execute_approved_cart_action(

    user_id,

    conversation_id,

    turn_id,

    approval_id,

    endpoint=None
):

    # Only an approval ID is accepted here.
    # Tool arguments are retrieved from the
    # customer-owned persistent approval.

    reservation = await asyncio.to_thread(

        reserve_cart_dispatch,

        user_id,

        conversation_id,

        turn_id,

        approval_id
    )

    if reservation is None:

        approval = await asyncio.to_thread(

            get_approval,

            user_id,

            conversation_id,

            approval_id
        )

        return {

            "status": "FAILED",

            "reason": "APPROVAL_EXPIRED",

            "approval": approval,

            "cart": None
        }

    guarded_operation = (
        build_guarded_cart_operation(
            reservation
        )
    )

    authorization = (
        build_dispatch_authorization(

            reservation,

            guarded_operation
        )
    )

    write_attempted = False

    tool_result = None

    reason = "DISPATCH_FAILED"

    try:

        async with open_agent_mcp_session(

            user_id=reservation.user_id,

            authorization_policy=authorization,

            endpoint=endpoint

        ) as client:

            # An authenticated read detects
            # already-stale approvals without
            # performing a write operation.

            current_cart = await execute_conversation_tool(

                client,

                reservation.user_id,

                reservation.conversation_id,

                reservation.turn_id,

                "view_cart",

                {}
            )

            current_revision = (

                current_cart.get("revision")
            )

            if (

                type(current_revision) is not int

                or current_revision < 0
            ):

                reason = "INVALID_CART_SNAPSHOT"

            elif (

                current_revision

                != reservation.expected_revision
            ):

                reason = "STALE_CART"

            elif (

                int(time.time())

                >= reservation.expires_at
            ):

                reason = "APPROVAL_EXPIRED"

            else:

                write_attempted = True

                # The actual mutation also validates
                # expected_revision inside its write
                # transaction, preventing race-based
                # stale-cart modifications.

                tool_result = await (
                    execute_conversation_tool(

                        client,

                        reservation.user_id,

                        reservation.conversation_id,

                        reservation.turn_id,

                        guarded_operation.tool_name,

                        guarded_operation.arguments
                    )
                )

    except asyncio.CancelledError:

        if tool_result is not None:

            outcome = "SUCCEEDED"

            reason = "TOOL_SUCCEEDED"

        elif write_attempted:

            outcome = "UNKNOWN"

            reason = "REQUEST_INTERRUPTED"

        else:

            outcome = "FAILED"

            reason = "REQUEST_INTERRUPTED"

        try:

            await asyncio.shield(

                finalize_dispatch(

                    reservation,

                    outcome,

                    reason,

                    tool_result
                )
            )

        except Exception:

            # Keep the durable reservation.
            # Never authorize another execution
            # automatically after interruption.

            pass

        raise

    except Exception as error:

        # A verified result remains valid even
        # if closing the MCP session fails.

        if tool_result is not None:

            return await finalize_dispatch(

                reservation,

                "SUCCEEDED",

                "TOOL_SUCCEEDED",

                tool_result
            )

        if not write_attempted:

            return await finalize_dispatch(

                reservation,

                "FAILED",

                "PRE_DISPATCH_FAILURE"
            )

        if isinstance(

            error,

            (

                AgentMCPAuthorizationError,

                AgentMCPValidationError
            )
        ):

            return await finalize_dispatch(

                reservation,

                "FAILED",

                "OPERATION_BLOCKED"
            )

        if (

            isinstance(error, AgentMCPExecutionError)

            and not error.outcome_unknown
        ):

            return await finalize_dispatch(

                reservation,

                "FAILED",

                "TOOL_FAILED"
            )

        # Once a mutation may have been dispatched,
        # an uncertain result must not be replayed
        # or incorrectly reported as a failure.

        return await finalize_dispatch(

            reservation,

            "UNKNOWN",

            "OUTCOME_REQUIRES_VERIFICATION"
        )

    if tool_result is not None:

        return await finalize_dispatch(

            reservation,

            "SUCCEEDED",

            "TOOL_SUCCEEDED",

            tool_result
        )

    return await finalize_dispatch(

        reservation,

        "FAILED",

        reason
    )
