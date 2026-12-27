"""Authenticated order preparation and confirmation; no placement from model output."""
import asyncio
import json
import re
import time
import unicodedata

from app.agent_action_policy import ExactActionAuthorization, normalize_action_proposal, make_place_order_operation
from app.agent_guardrails import suspicious_text, sanitize_untrusted_text, checkout_intent_allowed
from app.agent_approval_service import create_pending_approval
from app.agent_checkout_intent import is_checkout_request, preflight_order
from app.agent_mcp_client import (
    MCPToolDefinition, execute_conversation_tool, open_agent_mcp_session,
)
from app.agent_order_execution import execute_approved_order_action
from app.cart_service import CartConflictError
from app.conversation_service import get_running_turn, require_running_turn
from app.mcp_order_models import MCPPreviewItem, MCPDeliveryAddress
from app.order_service import (
    build_order_snapshot, validate_order_confirmation, OrderPreviewError,
    OrderConfirmationError, OrderDataIntegrityError, HIGH_VALUE_ORDER_THRESHOLD,
)
from app.transaction_manager import database_transaction

ORDER_PREVIEW_RULES = """Checkout is supported: call preview_order only when the
customer requests checkout, an order preview or placing an order. It prepares
a preview but never places an order. The server will show the actual order and
ask for explicit confirmation. Never ask for or generate a confirmation ID.
Do not claim an order has been placed, and never request place_order directly."""

class OrderPlanningError(Exception):
    pass

def order_preview_definition():
    return MCPToolDefinition(
        name="preview_order",
        description="Prepare a real checkout preview for the current cart. Does not place an order. No arguments.",
        input_schema={"type":"object", "properties":{}, "required":[], "additionalProperties":False},
        output_schema={"type":"object"},
    )

def safe_label(value, maximum=160):
    if not isinstance(value, str):
        raise OrderPlanningError("Invalid order display data.")
    value = sanitize_untrusted_text(value)
    value = " ".join("".join(" " if unicodedata.category(c).startswith("C") else c
                             for c in value).split())
    if not value or len(value) > maximum:
        raise OrderPlanningError("Invalid order display data.")
    return json.dumps(value, ensure_ascii=False)

def order_approval_text(snapshot, kind):
    """Generate exact confirmation text from the backend snapshot, never from the LLM."""
    price = snapshot["total_price"]
    eta = snapshot["eta_minutes"]
    items = snapshot["items"]
    if (type(price) is not int or price < 0 or type(eta) is not int or eta < 0
            or snapshot.get("currency") != "INR" or snapshot.get("order_mode") != "simulation"
            or snapshot.get("pricing_scope") != "dish_subtotal" or not items):
        raise OrderPlanningError("Invalid order preview.")
    if kind not in {"ORDER", "HIGH_VALUE_ORDER"}:
        raise OrderPlanningError("Invalid order approval kind.")
    if kind == "HIGH_VALUE_ORDER" and price <= HIGH_VALUE_ORDER_THRESHOLD:
        raise OrderPlanningError("Invalid high-value order.")
    if snapshot.get("requires_additional_confirmation") is not (price > HIGH_VALUE_ORDER_THRESHOLD):
        raise OrderPlanningError("Invalid order confirmation stage.")
    lines = ["Second confirmation required for a high-value order." if kind == "HIGH_VALUE_ORDER"
             else "Your Twiggy Genie order preview:"]
    total = 0
    quantity = 0
    seen = set()
    for item in items:
        count, unit, line = item["quantity"], item["unit_price"], item["line_total"]
        identifier = item["dish_id"]
        if (not isinstance(identifier, str) or identifier in seen or type(count) is not int
                or not 1 <= count <= 99 or type(unit) is not int or unit < 0
                or type(line) is not int or line != count * unit):
            raise OrderPlanningError("Invalid order item totals.")
        seen.add(identifier)
        total += line
        quantity += count
        lines.append(f"- {count} x {safe_label(item['dish_name'])} from "
                     f"{safe_label(item['restaurant'])} [dish {safe_label(identifier)}]: Rs. {unit} each, Rs. {line} subtotal.")
    if (total != price or snapshot.get("total_items") != len(items)
            or snapshot.get("total_quantity") != quantity):
        raise OrderPlanningError("Order subtotal could not be verified.")
    address = snapshot["delivery_address"]
    lines.extend([
        f"Dish subtotal: Rs. {price} (INR). Delivery charges, taxes and payment are not included.",
        f"Delivery: saved default address {safe_label(address['label'])}, "
        f"{safe_label(address['city'])}" + (f", {safe_label(address['state'])}." if address.get("state") else "."),
        f"Estimated delivery: {eta} minutes (approximate, not live traffic).",
        "Allergy checks use recorded catalog information; complete ingredients and "
        "cross-contamination cannot be independently verified.",
        "This is a simulated Twiggy order. No external order or payment will occur.",
    ])
    if kind == "ORDER" and price > HIGH_VALUE_ORDER_THRESHOLD:
        lines.append("Above Rs. 2,000: another explicit confirmation will be required after this one.")
    lines.append("Reply yes to confirm this exact order before the preview expires, or no to reject it.")
    text = "\n".join(lines)
    if len(text) > 16000:
        raise OrderPlanningError("Order preview exceeds safe display limits.")
    return text

def verified_confirmation(user_id, conversation_id, turn_id, result, kind):
    """Bind the returned credential to an owned, unexpired, unchanged backend snapshot."""
    if not isinstance(result, dict):
        raise OrderPlanningError("Invalid confirmation response.")
    initial = kind == "ORDER"
    if kind not in {"ORDER", "HIGH_VALUE_ORDER"}:
        raise OrderPlanningError("Invalid confirmation type.")
    stage = "initial" if initial else "high_value_confirmation"
    status = "AWAITING_CONFIRMATION" if initial else "AWAITING_ADDITIONAL_CONFIRMATION"
    if (result.get("status") != status or result.get("confirmation_stage") != stage
            or result.get("order_placed") is not False or result.get("order_mode") != "simulation"
            or result.get("order_id") is not None):
        raise OrderPlanningError("Order confirmation response failed verification.")
    token = result.get("confirmation_id")
    if not isinstance(token, str) or len(token) != 43:
        raise OrderPlanningError("Invalid internal confirmation credential.")
    with database_transaction(write=True) as conn:
        turn = require_running_turn(conn, user_id, conversation_id, turn_id)
        row, snapshot, actual_stage = validate_order_confirmation(conn, turn["user_id"], token)
        if actual_stage != stage or result.get("expires_at") != row["expires_at"]:
            raise OrderPlanningError("Order confirmation stage or expiry mismatch.")
        for field in ("total_price", "currency", "pricing_scope", "eta_minutes",
                      "platform", "order_mode", "requires_additional_confirmation"):
            if result.get(field) != snapshot[field]:
                raise OrderPlanningError("Order preview differs from the stored snapshot.")
        actual_items = [MCPPreviewItem.model_validate(i).model_dump() for i in snapshot["items"]]
        reported_items = [MCPPreviewItem.model_validate(i).model_dump() for i in result["items"]]
        if reported_items != actual_items:
            raise OrderPlanningError("Order items differ from the stored snapshot.")
        if initial:
            if any(result.get(k) != snapshot[k] for k in ("total_items", "total_quantity")):
                raise OrderPlanningError("Order quantities differ from the stored snapshot.")
            if MCPDeliveryAddress.model_validate(result["delivery_address"]).model_dump() != \
                    MCPDeliveryAddress.model_validate(snapshot["delivery_address"]).model_dump():
                raise OrderPlanningError("Order address differs from the stored snapshot.")
        if not initial and snapshot["total_price"] <= HIGH_VALUE_ORDER_THRESHOLD:
            raise OrderPlanningError("Unexpected extra confirmation.")
        return snapshot, row["expires_at"]

async def save_order_approval(user_id, conversation_id, turn_id, result, kind):
    snapshot, expires = await asyncio.to_thread(
        verified_confirmation, user_id, conversation_id, turn_id, result, kind,
    )
    answer = order_approval_text(snapshot, kind)
    operation = make_place_order_operation(result["confirmation_id"])
    await asyncio.to_thread(
        create_pending_approval, user_id, conversation_id, turn_id, operation, answer,
        approval_kind=kind, cart_revision=snapshot["cart_revision"], expires_at=expires,
    )
    return answer

async def prepare_order_preview(user_id, conversation_id, turn_id, arguments, endpoint=None):
    """Preview is preparation only, trusted server authorization limited to this one tool."""
    if not isinstance(arguments, dict) or arguments:
        return "Please request checkout without supplying a confirmation ID.", 0
    try:
        preflight = await asyncio.to_thread(preflight_order, user_id, conversation_id, turn_id)
    except OrderPreviewError as error:
        # Only known static service messages may be displayed. No raw SQL or
        # location details; leave cart and order unchanged on failure.
        known = {
            "Cannot preview an empty cart.": "Your cart is empty. Add a dish before checkout.",
            "Add a default delivery address before ordering.": "Add and select a default delivery address in Addresses, then request checkout again.",
            "Restaurant is closed.": "A restaurant in your cart is closed. Review the cart before checkout.",
            "Restaurant is outside your delivery city.": "A restaurant is outside your default delivery city. Choose a matching address or dishes in your delivery city.",
            "Delivery location is unavailable or unsupported.": "Your delivery location is unavailable or unsupported. Review your default address.",
        }
        return known.get(str(error), "Checkout is unavailable. Review your cart and default delivery address.") + " No order was placed.", 0
    except CartConflictError:
        return "Your cart has a safety, availability or saved-preference conflict. Review the cart issues before checkout. No order was placed.", 0
    if preflight is None:
        return "I could not verify a checkout request. Request a preview of your current cart; no order has been placed.", 0
    policy = ExactActionAuthorization(normalize_action_proposal("preview_order", {}))
    # No order credentials are passed to Gemini. The audit service prevents
    # repeated preview dispatch in the same turn.
    result = None
    try:
        async with open_agent_mcp_session(user_id=user_id, authorization_policy=policy,
                                          endpoint=endpoint) as client:
            result = await execute_conversation_tool(
                client, user_id, conversation_id, turn_id, "preview_order", {},
            )
    except Exception:
        if result is None:
            raise
        # A verified result survives teardown failure; do not repeat the tool.
    try:
        text = await save_order_approval(user_id, conversation_id, turn_id, result, "ORDER")
    except (OrderConfirmationError, OrderPlanningError):
        return "The order preview is no longer valid. No order was placed. Please request a fresh preview.", 1
    return text, 1

async def handle_approved_order(user_id, conversation_id, turn_id, claim, endpoint=None):
    """Only invoked after claim_pending_approval reads the persisted explicit yes."""
    result = await execute_approved_order_action(
        user_id, conversation_id, turn_id, claim.approval_id, endpoint=endpoint,
    )
    state = result["status"]
    if state == "UNKNOWN":
        return "The order outcome could not be verified. Do not repeat the operation; inspect your order history."
    if state == "FAILED":
        return "The order approval is no longer valid. No successful placement was verified. Please review checkout again."
    if state != "SUCCEEDED":
        raise OrderPlanningError("Invalid order execution outcome.")
    raw = result["order_result"]
    if claim.operation.tool_name == "preview_order":
        try:
            return await save_order_approval(user_id, conversation_id, turn_id, raw, "ORDER")
        except (OrderConfirmationError, OrderPlanningError):
            return "The preview is no longer valid. No order was placed. Please request checkout again."
    if raw["status"] == "AWAITING_ADDITIONAL_CONFIRMATION":
        try:
            return await save_order_approval(user_id, conversation_id, turn_id, raw, "HIGH_VALUE_ORDER")
        except (OrderConfirmationError, OrderPlanningError):
            return "The second confirmation expired or changed. No order was placed. Please request checkout again."
    if raw["status"] == "PLACED" and raw["order_placed"] is True:
        return (f"Simulated Twiggy order placed successfully. Order ID: {safe_label(raw['order_id'])}. "
                f"Dish subtotal: Rs. {raw['total_price']}. "
                f"Approximate delivery estimate: {raw['eta_minutes']} minutes. "
                "No external food order or payment was made.")
    raise OrderPlanningError("Unexpected order execution response.")
