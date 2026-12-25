"""Dispatch order operations only from an owned, claimed, durable approval.

Raw order results are internal: never return them directly from a public agent
endpoint or provide confirmation credentials to an LLM.
"""
import asyncio
import time
from dataclasses import dataclass

from app.agent_action_policy import OperationSpec, AgentActionPolicyError, validate_identifier
from app.agent_approval_service import (
    AgentApprovalError, AgentApprovalConflictError, validate_operation,
    get_approval, finish_claimed_approval,
)
from app.agent_approved_execution import build_dispatch_authorization
from app.agent_mcp_client import (
    AgentMCPAuthorizationError, AgentMCPValidationError, AgentMCPExecutionError,
    open_agent_mcp_session, execute_conversation_tool,
)
from app.conversation_service import require_running_turn
from app.transaction_manager import database_transaction
from app.order_service import validate_order_confirmation, OrderConfirmationError

ORDER_KINDS = {
    "preview_order": {"ACTION"},
    "place_order": {"ORDER", "HIGH_VALUE_ORDER"},
}


@dataclass(frozen=True)
class OrderDispatchBlocked:
    reason: str


@dataclass(frozen=True)
class OrderDispatchReservation:
    approval_id: str
    user_id: str
    conversation_id: str
    turn_id: str
    operation: OperationSpec
    approval_kind: str
    expected_revision: int
    expires_at: int


def reserve_order_dispatch(user_id, conversation_id, turn_id, approval_id):
    with database_transaction(write=True) as conn:
        turn = require_running_turn(conn, user_id, conversation_id, turn_id)
        user_id = turn["user_id"]
        conversation_id = turn["conversation_id"]
        turn_id = turn["id"]
        row = conn.execute("""
            SELECT * FROM agent_action_approvals
            WHERE id = ? AND user_id = ? AND conversation_id = ?
              AND approval_turn_id = ? AND state = 'CLAIMED'
        """, (approval_id, user_id, conversation_id, turn_id)).fetchone()
        if row is None:
            raise AgentApprovalConflictError("No matching claimed order approval.")
        tool_name = row["tool_name"]
        if row["approval_kind"] not in ORDER_KINDS.get(tool_name, set()):
            raise AgentApprovalError("Approval is not an authorized order operation.")
        operation = OperationSpec(tool_name=tool_name, arguments_json=row["arguments_json"])
        validate_operation(operation)
        revision = row["cart_revision"]
        if type(revision) is not int or revision < 0:
            raise AgentApprovalError("Order approval requires a verified cart revision.")
        if conn.execute(
            "SELECT 1 FROM agent_action_dispatches WHERE approval_id = ?", (approval_id,)
        ).fetchone() is not None:
            raise AgentApprovalConflictError("Order approval already reserved; replay blocked.")
        now = int(time.time())
        if row["expires_at"] <= now:
            conn.execute("""
                UPDATE agent_action_approvals SET state = 'FAILED', resolved_at = ?
                WHERE id = ? AND state = 'CLAIMED'
            """, (now, approval_id))
            return None
        # Verify the real backend confirmation stage BEFORE authorizing placement.
        effective_expiry = row["expires_at"]
        if tool_name == "place_order":
            reason = None
            try:
                confirmation, snapshot, stage = validate_order_confirmation(
                    conn, user_id, operation.arguments["confirmation_id"]
                )
                expected_stage = ("initial" if row["approval_kind"] == "ORDER"
                                  else "high_value_confirmation")
                if stage != expected_stage:
                    reason = "CONFIRMATION_STAGE_MISMATCH"
                elif snapshot["cart_revision"] != revision:
                    reason = "STALE_CART"
                effective_expiry = min(effective_expiry, confirmation["expires_at"])
            except OrderConfirmationError:
                reason = "CONFIRMATION_NO_LONGER_VALID"
            if reason is not None:
                conn.execute("""
                    UPDATE agent_action_approvals SET state = 'FAILED', resolved_at = ?
                    WHERE id = ? AND state = 'CLAIMED'
                """, (int(time.time()), approval_id))
                return OrderDispatchBlocked(reason)
        conn.execute("""
            INSERT INTO agent_action_dispatches (approval_id, reserved_at)
            VALUES (?, ?)
        """, (approval_id, now))
        return OrderDispatchReservation(
            approval_id, user_id, conversation_id, turn_id, operation,
            row["approval_kind"], revision, effective_expiry,
        )


def require_internal_id(value):
    try:
        return validate_identifier(value)
    except AgentActionPolicyError as error:
        raise AgentApprovalError("Invalid order operation result.") from error


def validate_order_result(reservation, result):
    """Cross-field checks beyond the real MCP output-schema validation."""
    if not isinstance(result, dict) or result.get("order_mode") != "simulation":
        raise AgentApprovalError("Invalid simulated order result.")
    price = result.get("total_price")
    if type(price) is not int or price < 0 or result.get("currency") != "INR":
        raise AgentApprovalError("Invalid order total.")
    status = result.get("status")
    if reservation.operation.tool_name == "preview_order":
        if status != "AWAITING_CONFIRMATION" or result.get("order_placed") is not False:
            raise AgentApprovalError("Preview must not place an order.")
        require_internal_id(result.get("confirmation_id"))
        if type(result.get("expires_at")) is not int:
            raise AgentApprovalError("Invalid preview expiration.")
        if result.get("requires_additional_confirmation") is not (price > 2000):
            raise AgentApprovalError("Unexpected high-value preview flag.")
    elif reservation.operation.tool_name == "place_order":
        if status == "PLACED":
            if result.get("order_placed") is not True:
                raise AgentApprovalError("Placement is not verified.")
            require_internal_id(result.get("order_id"))
            # First approval is never enough for a high-value order.
            if price > 2000 and reservation.approval_kind != "HIGH_VALUE_ORDER":
                raise AgentApprovalError("High-value placement requires a second approval.")
            if price <= 2000 and reservation.approval_kind == "HIGH_VALUE_ORDER":
                raise AgentApprovalError("Unexpected high-value placement stage.")
        elif status == "AWAITING_ADDITIONAL_CONFIRMATION":
            if (
                reservation.approval_kind != "ORDER"
                or price <= 2000
                or result.get("order_placed") is not False
                or result.get("requires_additional_confirmation") is not True
                or result.get("order_id") is not None
                or type(result.get("expires_at")) is not int
            ):
                raise AgentApprovalError("Invalid additional confirmation stage.")
            next_id = require_internal_id(result.get("confirmation_id"))
            if next_id == reservation.operation.arguments["confirmation_id"]:
                raise AgentApprovalError("Second approval must have a new confirmation ID.")
        else:
            raise AgentApprovalError("Unexpected order placement status.")
    else:
        raise AgentApprovalError("Unsupported order result.")
    return result


async def finish_order_dispatch(reservation, status, reason, order_result=None):
    approval = await asyncio.to_thread(
        finish_claimed_approval, reservation.user_id, reservation.conversation_id,
        reservation.turn_id, reservation.approval_id, status,
    )
    return {
        "status": status, "reason": reason, "approval": approval,
        "order_result": order_result if status == "SUCCEEDED" else None,
    }


async def execute_approved_order_action(
    user_id, conversation_id, turn_id, approval_id, endpoint=None,
):
    reservation = await asyncio.to_thread(
        reserve_order_dispatch, user_id, conversation_id, turn_id, approval_id,
    )
    if reservation is None or isinstance(reservation, OrderDispatchBlocked):
        approval = await asyncio.to_thread(get_approval, user_id, conversation_id, approval_id)
        reason = "APPROVAL_EXPIRED" if reservation is None else reservation.reason
        return {"status": "FAILED", "reason": reason,
                "approval": approval, "order_result": None}
    authorize = build_dispatch_authorization(reservation, reservation.operation)
    attempted = False
    result = None
    reason = "PRE_DISPATCH_FAILURE"
    try:
        async with open_agent_mcp_session(
            user_id=reservation.user_id, authorization_policy=authorize, endpoint=endpoint,
        ) as client:
            current = await execute_conversation_tool(
                client, reservation.user_id, reservation.conversation_id,
                reservation.turn_id, "view_cart", {},
            )
            revision = current.get("revision")
            if type(revision) is not int or revision < 0:
                reason = "INVALID_CART_SNAPSHOT"
            elif revision != reservation.expected_revision:
                reason = "STALE_CART"
            elif int(time.time()) >= reservation.expires_at:
                reason = "APPROVAL_EXPIRED"
            else:
                attempted = True
                raw = await execute_conversation_tool(
                    client, reservation.user_id, reservation.conversation_id,
                    reservation.turn_id, reservation.operation.tool_name,
                    reservation.operation.arguments,
                )
                # Placement also performs its existing atomic confirmation /
                # cart snapshot / address / budget / safety checks on the server.
                result = validate_order_result(reservation, raw)
    except asyncio.CancelledError:
        status = "SUCCEEDED" if result is not None else "UNKNOWN" if attempted else "FAILED"
        try:
            await asyncio.shield(finish_order_dispatch(
                reservation, status, "TOOL_SUCCEEDED" if result is not None else "REQUEST_INTERRUPTED", result,
            ))
        except Exception:
            # Keep reservation; never re-dispatch on disconnect or uncertain persistence.
            pass
        raise
    except Exception as error:
        if result is not None:
            return await finish_order_dispatch(reservation, "SUCCEEDED", "TOOL_SUCCEEDED", result)
        if not attempted:
            return await finish_order_dispatch(reservation, "FAILED", "PRE_DISPATCH_FAILURE")
        if isinstance(error, (AgentMCPAuthorizationError, AgentMCPValidationError)):
            return await finish_order_dispatch(reservation, "FAILED", "OPERATION_BLOCKED")
        if isinstance(error, AgentMCPExecutionError) and not error.outcome_unknown:
            return await finish_order_dispatch(reservation, "FAILED", "TOOL_FAILED")
        return await finish_order_dispatch(reservation, "UNKNOWN", "OUTCOME_REQUIRES_VERIFICATION")
    if result is not None:
        return await finish_order_dispatch(reservation, "SUCCEEDED", "TOOL_SUCCEEDED", result)
    return await finish_order_dispatch(reservation, "FAILED", reason)
