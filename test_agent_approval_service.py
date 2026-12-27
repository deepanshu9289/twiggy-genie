
import time
import unittest

from unittest.mock import patch
from uuid import uuid4

from test_order_preview import OrderPreviewFixture

from app.transaction_manager import database_transaction

from app.conversation_database import create_conversation_tables

from app.agent_action_database import create_agent_action_tables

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

from app.agent_mcp_client import AgentMCPAuthorizationError

from app.agent_action_policy import (
    normalize_action_proposal,
    make_place_order_operation,
    ExactActionAuthorization
)

from app.agent_approval_service import (
    AgentApprovalError,
    AgentApprovalConflictError,
    create_pending_approval,
    claim_pending_approval,
    finish_claimed_approval,
    get_approval
)


class TestAgentApprovalService(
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

        self.proposal_text = (
            "Add two Paneer Rice items to your cart. "
            "Reply yes to approve."
        )


    def new_turn(self, message):

        return begin_turn(
            self.user_id,
            self.conversation_id,
            message,
            str(uuid4())
        )["turn"]


    def finish_turn(self, turn, text):

        return complete_turn(
            self.user_id,
            self.conversation_id,
            turn["id"],
            text,
            "gemini",
            "gemini-3.5-flash-lite"
        )


    def add_operation(self):

        return normalize_action_proposal(
            "add_to_cart",
            {
                "dish_id": "D1",
                "quantity": 2
            }
        )


    def make_proposal(
        self,
        expires_at=None,
        assistant_text=None
    ):

        turn = self.new_turn(
            "Add two Paneer Rice items."
        )

        approval = create_pending_approval(
            self.user_id,
            self.conversation_id,
            turn["id"],
            self.add_operation(),
            self.proposal_text,
            cart_revision=0,
            expires_at=expires_at
        )

        self.finish_turn(
            turn,
            (
                assistant_text
                if assistant_text is not None
                else self.proposal_text
            )
        )

        return approval


    def claim(self, text="yes"):

        turn = self.new_turn(text)

        result = claim_pending_approval(
            self.user_id,
            self.conversation_id,
            turn["id"]
        )

        return turn, result


    def record_success(self, turn):

        event = start_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            "add_to_cart"
        )

        finish_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            event["id"],
            True,
            {"dish_id": "D1"},
            10
        )


    def test_private_order_confirmation_hidden(self):

        turn = self.new_turn("Order my cart.")

        operation = make_place_order_operation(
            "private-server-confirmation"
        )

        with self.assertRaises(AgentApprovalError):

            create_pending_approval(
                self.user_id,
                self.conversation_id,
                turn["id"],
                operation,
                "Confirm private-server-confirmation.",
                approval_kind="ORDER"
            )

        approval = create_pending_approval(
            self.user_id,
            self.conversation_id,
            turn["id"],
            operation,
            "Order total: Rs. 100. Reply yes.",
            approval_kind="ORDER"
        )

        self.assertEqual(
            approval["state"],
            "PENDING"
        )

        self.assertNotIn(
            "private-server-confirmation",
            str(approval)
        )

        public = get_approval(
            self.user_id,
            self.conversation_id,
            approval["id"]
        )

        self.assertNotIn(
            "arguments_json",
            public
        )


    def test_explicit_customer_approval(self):

        approval = self.make_proposal()

        turn, result = self.claim("yes")

        self.assertEqual(
            result["status"],
            "CLAIMED"
        )

        claim = result["claim"]

        self.assertEqual(
            claim.approval_id,
            approval["id"]
        )

        self.assertEqual(
            claim.operation.arguments,
            {
                "dish_id": "D1",
                "quantity": 2
            }
        )


    def test_production_natural_cart_yes(self):
        self.make_proposal()
        _, result = self.claim("Yes, please add it.")
        self.assertEqual(result["status"], "CLAIMED")
        self.assertEqual(result["claim"].operation.arguments, {"dish_id": "D1", "quantity": 2})

    def test_production_conditional_cart_yes_not_approved(self):
        self.make_proposal()
        _, result = self.claim("Yes, please add it if it is cheaper.")
        self.assertEqual(result["status"], "SUPERSEDED")

    def test_production_action_specific_confirmation(self):
        from app.agent_spoken_intent import classify_pending_approval
        for phrase in ("Yes, please add it.", "yes add this item to my cart", "I said yes, add it please"):
            self.assertEqual(classify_pending_approval(phrase, "add_to_cart"), "APPROVE")
            for name in ("place_order", "cancel_order", "clear_cart", "remove_from_cart", "update_cart_quantity"):
                self.assertEqual(classify_pending_approval(phrase, name), "AMBIGUOUS")
        for phrase in ("yes please add it but add two", "yes please add it?", "no, add it", "yes please add D1", "yes please add it and place the order", "yess please add it"):
            self.assertEqual(classify_pending_approval(phrase, "add_to_cart"), "AMBIGUOUS")

    def test_customer_rejection(self):

        self.make_proposal()

        turn, result = self.claim("no")

        self.assertEqual(
            result["status"],
            "REJECTED"
        )

        self.assertNotIn("claim", result)


    def test_conditional_approval_not_accepted(self):

        self.make_proposal()

        turn, result = self.claim(
            "Yes but change the quantity."
        )

        self.assertEqual(
            result["status"],
            "SUPERSEDED"
        )


    def test_expired_approval_rejected(self):

        expiration = int(time.time()) + 10

        self.make_proposal(
            expires_at=expiration
        )

        turn = self.new_turn("yes")

        with patch(
            "app.agent_approval_service.time.time",
            return_value=expiration + 1
        ):

            result = claim_pending_approval(
                self.user_id,
                self.conversation_id,
                turn["id"]
            )

        self.assertEqual(
            result["status"],
            "EXPIRED"
        )


    def test_proposal_message_mismatch_rejected(self):

        self.make_proposal(
            assistant_text="Different approval message."
        )

        turn, result = self.claim("yes")

        self.assertEqual(
            result["status"],
            "SUPERSEDED"
        )


    def test_other_customer_cannot_read_approval(self):

        approval = self.make_proposal()

        with self.assertRaises(ConversationError):

            get_approval(
                self.other_user_id,
                self.conversation_id,
                approval["id"]
            )


    def test_duplicate_claim_not_replayed(self):

        self.make_proposal()

        turn, first = self.claim("yes")

        second = claim_pending_approval(
            self.user_id,
            self.conversation_id,
            turn["id"]
        )

        self.assertEqual(
            first["status"],
            "CLAIMED"
        )

        self.assertEqual(
            second["status"],
            "ALREADY_CLAIMED"
        )

        self.assertNotIn("claim", second)


    def test_success_without_tool_event_rejected(self):

        approval = self.make_proposal()

        turn, result = self.claim()

        with self.assertRaises(
            AgentApprovalConflictError
        ):

            finish_claimed_approval(
                self.user_id,
                self.conversation_id,
                turn["id"],
                approval["id"],
                "SUCCEEDED"
            )


    def test_verified_success_persisted(self):

        approval = self.make_proposal()

        turn, result = self.claim()

        self.record_success(turn)

        completed = finish_claimed_approval(
            self.user_id,
            self.conversation_id,
            turn["id"],
            approval["id"],
            "SUCCEEDED"
        )

        self.assertEqual(
            completed["state"],
            "SUCCEEDED"
        )


    def test_unknown_outcome_blocks_new_approval(self):

        approval = self.make_proposal()

        turn, result = self.claim()

        finish_claimed_approval(
            self.user_id,
            self.conversation_id,
            turn["id"],
            approval["id"],
            "UNKNOWN"
        )

        with self.assertRaises(
            AgentApprovalConflictError
        ):

            create_pending_approval(
                self.user_id,
                self.conversation_id,
                turn["id"],
                self.add_operation(),
                self.proposal_text,
                cart_revision=0
            )


    def test_unresolved_tool_cannot_mark_failed(self):

        approval = self.make_proposal()

        turn, result = self.claim()

        start_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            "add_to_cart"
        )

        with self.assertRaises(
            AgentApprovalConflictError
        ):

            finish_claimed_approval(
                self.user_id,
                self.conversation_id,
                turn["id"],
                approval["id"],
                "FAILED"
            )


    def test_mcp_exception_based_authorization(self):

        operation = self.add_operation()

        policy = ExactActionAuthorization(operation)

        with self.assertRaises(
            AgentMCPAuthorizationError
        ):

            policy(
                "place_order",
                {
                    "confirmation_id": "fake",
                    "confirm": True
                }
            )

        policy(
            operation.tool_name,
            operation.arguments
        )

        with self.assertRaises(
            AgentMCPAuthorizationError
        ):

            policy(
                operation.tool_name,
                operation.arguments
            )


    def test_idempotent_schema_and_foreign_keys(self):

        create_agent_action_tables()
        create_agent_action_tables()

        self.make_proposal()

        with database_transaction() as conn:

            violations = conn.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

        self.assertEqual(len(violations), 0)


    def test_cart_revision_required(self):

        turn = self.new_turn("Add paneer.")

        with self.assertRaises(AgentApprovalError):

            create_pending_approval(
                self.user_id,
                self.conversation_id,
                turn["id"],
                self.add_operation(),
                self.proposal_text
            )


if __name__ == "__main__":

    unittest.main(verbosity=2)
