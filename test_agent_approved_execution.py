
import asyncio
import time
import unittest

from uuid import uuid4

from types import SimpleNamespace

from contextlib import asynccontextmanager

from concurrent.futures import ThreadPoolExecutor

from unittest.mock import patch

from test_order_preview import (
    OrderPreviewFixture
)

from app.cart_service import (
    add_to_cart,
    view_cart
)

from app.conversation_database import (
    create_conversation_tables
)

from app.agent_action_database import (
    create_agent_action_tables
)

from app.conversation_service import (
    ConversationError,
    create_conversation,
    begin_turn,
    complete_turn
)

from app.agent_tool_activity import (
    start_tool_event,
    finish_tool_event
)

from app.agent_mcp_client import (
    AgentMCPAuthorizationError,
    AgentMCPExecutionError
)

from app.agent_action_policy import (
    normalize_action_proposal
)

from app.agent_approval_service import (
    AgentApprovalConflictError,
    create_pending_approval,
    claim_pending_approval,
    get_approval
)

from app.agent_approved_execution import (

    reserve_cart_dispatch,

    build_guarded_cart_operation,

    build_dispatch_authorization,

    execute_approved_cart_action
)


class TestAgentApprovedExecution(

    OrderPreviewFixture,

    unittest.TestCase
):

    def setUp(self):

        super().setUp()

        create_conversation_tables()

        create_agent_action_tables()

        conversation = create_conversation(

            self.user_id
        )

        self.conversation_id = conversation["id"]

        self.calls = []


    def create_turn(self, text):

        return begin_turn(

            self.user_id,

            self.conversation_id,

            text,

            str(uuid4())

        )["turn"]


    def prepare_approval(
        self,
        expires_at=None
    ):

        revision = view_cart(

            self.user_id

        )["revision"]

        proposing_turn = self.create_turn(

            "Add Paneer Rice."
        )

        operation = normalize_action_proposal(

            "add_to_cart",

            {

                "dish_id": "D1",

                "quantity": 1
            }
        )

        proposal_text = (

            "Add one Paneer Rice. "
            "Reply yes to approve."
        )

        approval = create_pending_approval(

            self.user_id,

            self.conversation_id,

            proposing_turn["id"],

            operation,

            proposal_text,

            cart_revision=revision,

            expires_at=expires_at
        )

        complete_turn(

            self.user_id,

            self.conversation_id,

            proposing_turn["id"],

            proposal_text,

            "gemini",

            "gemini-3.5-flash-lite"
        )

        approving_turn = self.create_turn(

            "yes"
        )

        claimed = claim_pending_approval(

            self.user_id,

            self.conversation_id,

            approving_turn["id"]
        )

        self.assertEqual(

            claimed["status"],

            "CLAIMED"
        )

        return approval, approving_turn


    def reserve(
        self,
        approval,
        turn
    ):

        return reserve_cart_dispatch(

            self.user_id,

            self.conversation_id,

            turn["id"],

            approval["id"]
        )


    def read_approval(self, approval):

        return get_approval(

            self.user_id,

            self.conversation_id,

            approval["id"]
        )


    # ==========================================
    # ISOLATED TRANSPORT TEST HARNESS
    # ==========================================

    def execute(

        self,

        approval,

        turn,

        mode="success"
    ):

        @asynccontextmanager
        async def fake_session(**kwargs):

            if mode == "connection_failure":

                raise RuntimeError(
                    "Test connection failure."
                )

            yield SimpleNamespace(

                user_id=kwargs["user_id"],

                policy=kwargs[
                    "authorization_policy"
                ]
            )

        async def fake_execute(

            client,

            user_id,

            conversation_id,

            turn_id,

            tool_name,

            arguments
        ):

            client.policy(

                tool_name,

                arguments
            )

            self.calls.append(

                tool_name
            )

            if (

                mode == "missing_audit"

                and tool_name == "add_to_cart"
            ):

                return {"revision": 1}

            event = start_tool_event(

                user_id,

                conversation_id,

                turn_id,

                tool_name
            )

            if tool_name == "view_cart":

                result = view_cart(
                    user_id
                )

            elif tool_name == "add_to_cart":

                if mode == "unknown":

                    raise AgentMCPExecutionError(

                        "Uncertain test operation.",

                        outcome_unknown=True
                    )

                # Use the actual cart service
                # against the isolated database.

                result = add_to_cart(

                    user_id,

                    arguments["dish_id"],

                    arguments["quantity"],

                    expected_revision=(
                        arguments["expected_revision"]
                    )
                )

            else:

                raise AssertionError(

                    "Unexpected test operation."
                )

            finish_tool_event(

                user_id,

                conversation_id,

                turn_id,

                event["id"],

                True,

                result,

                10
            )

            return result

        with patch(

            "app.agent_approved_execution."
            "open_agent_mcp_session",

            side_effect=fake_session

        ), patch(

            "app.agent_approved_execution."
            "execute_conversation_tool",

            side_effect=fake_execute
        ):

            return asyncio.run(

                execute_approved_cart_action(

                    self.user_id,

                    self.conversation_id,

                    turn["id"],

                    approval["id"]
                )
            )


    # ==========================================
    # DURABLE DISPATCH RESERVATION
    # ==========================================

    def test_reservation_single_use(self):

        approval, turn = (

            self.prepare_approval()
        )

        reservation = self.reserve(

            approval,

            turn
        )

        self.assertEqual(

            reservation.approval_id,

            approval["id"]
        )

        with self.assertRaises(
            AgentApprovalConflictError
        ):

            self.reserve(

                approval,

                turn
            )


    def test_other_customer_reservation_rejected(
        self
    ):

        approval, turn = (

            self.prepare_approval()
        )

        with self.assertRaises(
            ConversationError
        ):

            reserve_cart_dispatch(

                self.other_user_id,

                self.conversation_id,

                turn["id"],

                approval["id"]
            )


    def test_expired_dispatch_rejected(self):

        expiration = int(time.time()) + 10

        approval, turn = (

            self.prepare_approval(

                expires_at=expiration
            )
        )

        with patch(

            "app.agent_approved_execution.time.time",

            return_value=expiration + 1
        ):

            reservation = self.reserve(

                approval,

                turn
            )

        self.assertIsNone(reservation)

        self.assertEqual(

            self.read_approval(approval)["state"],

            "FAILED"
        )


    # ==========================================
    # SUCCESSFUL APPROVED MUTATION
    # ==========================================

    def test_approved_cart_action_succeeds(
        self
    ):

        approval, turn = (

            self.prepare_approval()
        )

        result = self.execute(

            approval,

            turn
        )

        self.assertEqual(

            result["status"],

            "SUCCEEDED"
        )

        self.assertEqual(

            result["cart"]["total_quantity"],

            1
        )

        self.assertEqual(

            self.calls,

            [
                "view_cart",
                "add_to_cart"
            ]
        )

        self.assertEqual(

            self.read_approval(approval)["state"],

            "SUCCEEDED"
        )


    # ==========================================
    # STALE CART PROTECTION
    # ==========================================

    def test_stale_cart_detected_before_dispatch(
        self
    ):

        approval, turn = (

            self.prepare_approval()
        )

        add_to_cart(

            self.user_id,

            "D1",

            1
        )

        result = self.execute(

            approval,

            turn
        )

        self.assertEqual(

            result["status"],

            "FAILED"
        )

        self.assertEqual(

            result["reason"],

            "STALE_CART"
        )

        self.assertEqual(

            self.calls,

            ["view_cart"]
        )

        self.assertEqual(

            view_cart(
                self.user_id
            )["total_quantity"],

            1
        )


    # ==========================================
    # UNCERTAIN OUTCOME
    # ==========================================

    def test_unknown_mutation_outcome_not_replayed(
        self
    ):

        approval, turn = (

            self.prepare_approval()
        )

        result = self.execute(

            approval,

            turn,

            mode="unknown"
        )

        self.assertEqual(

            result["status"],

            "UNKNOWN"
        )

        self.assertIsNone(

            result["cart"]
        )

        with self.assertRaises(
            AgentApprovalConflictError
        ):

            self.reserve(

                approval,

                turn
            )


    # ==========================================
    # PRE-DISPATCH FAILURE
    # ==========================================

    def test_connection_failure_before_dispatch(
        self
    ):

        approval, turn = (

            self.prepare_approval()
        )

        result = self.execute(

            approval,

            turn,

            mode="connection_failure"
        )

        self.assertEqual(

            result["status"],

            "FAILED"
        )

        self.assertEqual(

            result["reason"],

            "PRE_DISPATCH_FAILURE"
        )

        self.assertEqual(

            self.calls,

            []
        )


    # ==========================================
    # EXECUTION REPLAY PROTECTION
    # ==========================================

    def test_completed_execution_not_replayed(
        self
    ):

        approval, turn = (

            self.prepare_approval()
        )

        self.execute(

            approval,

            turn
        )

        with self.assertRaises(
            AgentApprovalConflictError
        ):

            self.execute(

                approval,

                turn
            )

        self.assertEqual(

            view_cart(
                self.user_id
            )["total_quantity"],

            1
        )


    def test_concurrent_dispatch_reservation(
        self
    ):

        approval, turn = (

            self.prepare_approval()
        )

        def attempt(_):

            try:

                self.reserve(

                    approval,

                    turn
                )

                return "RESERVED"

            except AgentApprovalConflictError:

                return "BLOCKED"

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            results = list(

                executor.map(

                    attempt,

                    range(2)
                )
            )

        self.assertEqual(

            results.count("RESERVED"),

            1
        )

        self.assertEqual(

            results.count("BLOCKED"),

            1
        )


    # ==========================================
    # VERIFIED AUDIT REQUIREMENT
    # ==========================================

    def test_success_without_audit_rejected(
        self
    ):

        approval, turn = (

            self.prepare_approval()
        )

        with self.assertRaises(
            AgentApprovalConflictError
        ):

            self.execute(

                approval,

                turn,

                mode="missing_audit"
            )

        self.assertEqual(

            self.read_approval(approval)["state"],

            "CLAIMED"
        )


    # ==========================================
    # EXPIRING AUTHORIZATION
    # ==========================================

    def test_authorization_expires_before_write(
        self
    ):

        approval, turn = (

            self.prepare_approval()
        )

        reservation = self.reserve(

            approval,

            turn
        )

        operation = (
            build_guarded_cart_operation(
                reservation
            )
        )

        authorize = (
            build_dispatch_authorization(

                reservation,

                operation
            )
        )

        with patch(

            "app.agent_approved_execution.time.time",

            return_value=reservation.expires_at
        ):

            with self.assertRaises(
                AgentMCPAuthorizationError
            ):

                authorize(

                    operation.tool_name,

                    operation.arguments
                )


if __name__ == "__main__":

    unittest.main(verbosity=2)
