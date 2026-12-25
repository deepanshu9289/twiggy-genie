import asyncio
import time
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.agent_action_policy import normalize_action_proposal, make_place_order_operation
from app.agent_approval_service import (
    AgentApprovalError, AgentApprovalConflictError, create_pending_approval,
    claim_pending_approval,
)
from app.agent_order_execution import (
    OrderDispatchReservation, execute_approved_order_action,
    reserve_order_dispatch, validate_order_result,
)
from app.agent_mcp_client import AgentMCPExecutionError, AgentMCPAuthorizationError

MODULE = "app.agent_order_execution."
NOW = int(time.time())

def reservation(name="preview_order", kind="ACTION"):
    operation = (normalize_action_proposal("preview_order", {}) if name == "preview_order"
                 else make_place_order_operation("confirmation-one"))
    return OrderDispatchReservation("approval", "user", "conversation", "turn",
                                    operation, kind, 7, int(time.time()) + 60)

def preview(**updates):
    return {
        "status": "AWAITING_CONFIRMATION", "order_placed": False,
        "order_mode": "simulation", "total_price": 100, "currency": "INR",
        "confirmation_id": "confirmation-one", "expires_at": NOW + 300,
        "requires_additional_confirmation": False, **updates,
    }

def placed(**updates):
    return {
        "status": "PLACED", "order_placed": True, "order_mode": "simulation",
        "total_price": 100, "currency": "INR", "order_id": "order-one", **updates,
    }

def additional(**updates):
    return {
        "status": "AWAITING_ADDITIONAL_CONFIRMATION", "order_placed": False,
        "order_mode": "simulation", "total_price": 2001, "currency": "INR",
        "order_id": None, "confirmation_id": "confirmation-two",
        "expires_at": NOW + 300, "requires_additional_confirmation": True, **updates,
    }

class TestOrderResultValidation(unittest.TestCase):
    def test_preview(self):
        data = preview()
        self.assertIs(validate_order_result(reservation(), data), data)

    def test_preview_cannot_place(self):
        with self.assertRaises(AgentApprovalError):
            validate_order_result(reservation(), preview(order_placed=True))

    def test_boolean_price_not_accepted(self):
        with self.assertRaises(AgentApprovalError):
            validate_order_result(reservation(), preview(total_price=True))

    def test_high_value_preview_boundary(self):
        validate_order_result(reservation(), preview(total_price=2000))
        validate_order_result(reservation(), preview(
            total_price=2001, requires_additional_confirmation=True))
        with self.assertRaises(AgentApprovalError):
            validate_order_result(reservation(), preview(total_price=2001))

    def test_verified_placement(self):
        validate_order_result(reservation("place_order", "ORDER"), placed())

    def test_placement_requires_order_id(self):
        with self.assertRaises(AgentApprovalError):
            validate_order_result(reservation("place_order", "ORDER"), placed(order_id=None))

    def test_high_value_first_result_must_not_be_placed(self):
        with self.assertRaises(AgentApprovalError):
            validate_order_result(reservation("place_order", "ORDER"), placed(total_price=2001))

    def test_additional_confirmation(self):
        validate_order_result(reservation("place_order", "ORDER"), additional())

    def test_additional_confirmation_id_cannot_be_reused(self):
        with self.assertRaises(AgentApprovalError):
            validate_order_result(reservation("place_order", "ORDER"), additional(
                confirmation_id="confirmation-one"))

    def test_high_value_second_result(self):
        validate_order_result(reservation("place_order", "HIGH_VALUE_ORDER"), placed(total_price=2001))

    def test_third_confirmation_not_supported(self):
        with self.assertRaises(AgentApprovalError):
            validate_order_result(reservation("place_order", "HIGH_VALUE_ORDER"), additional())

    def test_non_simulated_result_rejected(self):
        with self.assertRaises(AgentApprovalError):
            validate_order_result(reservation(), preview(order_mode="live"))


class TestOrderDispatchRouting(unittest.IsolatedAsyncioTestCase):
    async def run_dispatch(self, reserved, results):
        seen = []
        @asynccontextmanager
        async def session(**kwargs):
            seen.append(kwargs)
            yield SimpleNamespace(user_id=reserved.user_id)

        async def finish(r, status, reason, order_result=None):
            return {"status": status, "reason": reason, "order_result": order_result}

        with patch(MODULE+"reserve_order_dispatch", return_value=reserved), \
             patch(MODULE+"open_agent_mcp_session", new=session), \
             patch(MODULE+"execute_conversation_tool", new_callable=AsyncMock, side_effect=results) as call, \
             patch(MODULE+"finish_order_dispatch", side_effect=finish) as complete:
            result = await execute_approved_order_action("user", "conversation", "turn", "approval")
        return result, call, complete, seen

    async def test_preview_exact_operation(self):
        result, call, _, seen = await self.run_dispatch(
            reservation(), [{"revision": 7}, preview()])
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(call.await_args_list[1].args[4:], ("preview_order", {}))
        policy = seen[0]["authorization_policy"]
        with self.assertRaises(AgentMCPAuthorizationError):
            policy("place_order", {"confirmation_id": "fake", "confirm": True})
        policy("preview_order", {})
        with self.assertRaises(AgentMCPAuthorizationError):
            policy("preview_order", {})

    async def test_placement_uses_server_owned_confirmation(self):
        result, call, _, _ = await self.run_dispatch(
            reservation("place_order", "ORDER"), [{"revision": 7}, placed()])
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(call.await_args_list[1].args[4:],
                         ("place_order", {"confirmation_id": "confirmation-one", "confirm": True}))

    async def test_stale_cart_no_order_operation(self):
        result, call, _, _ = await self.run_dispatch(reservation(), [{"revision": 8}])
        self.assertEqual(result["reason"], "STALE_CART")
        self.assertEqual(call.await_count, 1)

    async def test_unknown_mutation_no_retry(self):
        result, call, _, _ = await self.run_dispatch(
            reservation("place_order", "ORDER"), [{"revision": 7},
                AgentMCPExecutionError("Transport interruption", outcome_unknown=True)])
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertEqual(call.await_count, 2)
        self.assertIsNone(result["order_result"])

    async def test_invalid_mutation_result_unknown(self):
        result, _, _, _ = await self.run_dispatch(
            reservation(), [{"revision": 7}, preview(order_placed=True)])
        self.assertEqual(result["status"], "UNKNOWN")

    async def test_auth_failure_not_retried(self):
        result, call, _, _ = await self.run_dispatch(
            reservation(), [{"revision": 7}, AgentMCPAuthorizationError("Blocked")])
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(call.await_count, 2)

    async def test_invalid_cart_snapshot_no_mutation(self):
        result, call, _, _ = await self.run_dispatch(reservation(), [{"revision": True}])
        self.assertEqual(result["reason"], "INVALID_CART_SNAPSHOT")
        self.assertEqual(call.await_count, 1)


from test_order_preview import OrderPreviewFixture

class TestPersistentOrderDispatch(OrderPreviewFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        from app.conversation_database import create_conversation_tables
        from app.agent_action_database import create_agent_action_tables
        from app.conversation_service import create_conversation
        from app.cart_service import add_to_cart, view_cart
        create_conversation_tables()
        create_agent_action_tables()
        self.prepare_address()
        add_to_cart(self.user_id, "D1", 1)
        self.revision = view_cart(self.user_id)["revision"]
        self.conversation_id = create_conversation(self.user_id, "Order dispatch fixture")["id"]

    def claim(self, operation, kind="ACTION"):
        from app.conversation_service import begin_turn, complete_turn
        turn = begin_turn(self.user_id, self.conversation_id, "Review order", str(uuid4()))["turn"]
        text = "Approve this exact test operation?"
        create_pending_approval(self.user_id, self.conversation_id, turn["id"], operation,
                                text, approval_kind=kind, cart_revision=self.revision)
        complete_turn(self.user_id, self.conversation_id, turn["id"], text, "gemini", "test-model")
        second = begin_turn(self.user_id, self.conversation_id, "yes", str(uuid4()))["turn"]
        claim = claim_pending_approval(self.user_id, self.conversation_id, second["id"])["claim"]
        return second["id"], claim.approval_id

    def test_reservation_is_single_use(self):
        turn_id, approval_id = self.claim(normalize_action_proposal("preview_order", {}))
        reserved = reserve_order_dispatch(self.user_id, self.conversation_id, turn_id, approval_id)
        self.assertEqual(reserved.operation.tool_name, "preview_order")
        self.assertEqual(reserved.expected_revision, self.revision)
        with self.assertRaises(AgentApprovalConflictError):
            reserve_order_dispatch(self.user_id, self.conversation_id, turn_id, approval_id)

    def test_wrong_approval_id_rejected(self):
        turn_id, approval_id = self.claim(normalize_action_proposal("preview_order", {}))
        with self.assertRaises(AgentApprovalConflictError):
            reserve_order_dispatch(self.user_id, self.conversation_id, turn_id, str(uuid4()))

    def test_cart_approval_cannot_be_order_dispatch(self):
        turn_id, approval_id = self.claim(normalize_action_proposal("clear_cart", {}))
        with self.assertRaises(AgentApprovalError):
            reserve_order_dispatch(self.user_id, self.conversation_id, turn_id, approval_id)

    def test_actual_preview_with_persisted_approval_and_audit(self):
        from app.cart_service import view_cart
        from app.order_service import preview_order
        from app.agent_tool_activity import list_tool_events
        turn_id, approval_id = self.claim(normalize_action_proposal("preview_order", {}))
        user_id = self.user_id
        @asynccontextmanager
        async def session(**kwargs):
            policy = kwargs["authorization_policy"]
            class Client:
                async def call_tool(self, name, arguments=None, before_dispatch=None):
                    policy(name, arguments)
                    await before_dispatch()
                    if name == "view_cart":
                        return view_cart(user_id)
                    if name == "preview_order":
                        return preview_order(user_id)
                    raise AssertionError("Unexpected tool")
            client = Client()
            client.user_id = user_id
            yield client
        with patch(MODULE+"open_agent_mcp_session", new=session):
            result = asyncio.run(execute_approved_order_action(
                user_id, self.conversation_id, turn_id, approval_id))
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertFalse(result["order_result"]["order_placed"])
        self.assertEqual(view_cart(user_id)["revision"], self.revision)
        events = list_tool_events(user_id, self.conversation_id, turn_id)
        self.assertEqual([e["event_type"] for e in events if e["tool_name"] == "preview_order"],
                         ["STARTED", "SUCCEEDED"])


    def test_actual_placement_with_persisted_approval_and_audit(self):
        from app.cart_service import view_cart
        from app.order_service import preview_order, place_order
        from app.agent_tool_activity import list_tool_events
        user_id = self.user_id
        actual_preview = preview_order(user_id)
        operation = make_place_order_operation(actual_preview["confirmation_id"])
        turn_id, approval_id = self.claim(operation, "ORDER")

        @asynccontextmanager
        async def session(**kwargs):
            policy = kwargs["authorization_policy"]
            class Client:
                async def call_tool(self, name, arguments=None, before_dispatch=None):
                    policy(name, arguments)
                    await before_dispatch()
                    if name == "view_cart":
                        return view_cart(user_id)
                    if name == "place_order":
                        return place_order(user_id, arguments["confirmation_id"], arguments["confirm"])
                    raise AssertionError("Unexpected tool")
            client = Client()
            client.user_id = user_id
            yield client

        with patch(MODULE+"open_agent_mcp_session", new=session):
            result = asyncio.run(execute_approved_order_action(
                user_id, self.conversation_id, turn_id, approval_id))
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["order_result"]["status"], "PLACED")
        self.assertTrue(result["order_result"]["order_placed"])
        self.assertTrue(view_cart(user_id)["is_empty"])
        events = list_tool_events(user_id, self.conversation_id, turn_id)
        self.assertEqual([e["event_type"] for e in events if e["tool_name"] == "place_order"],
                         ["STARTED", "SUCCEEDED"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
