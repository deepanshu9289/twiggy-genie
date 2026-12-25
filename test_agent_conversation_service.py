
import asyncio
import unittest

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from test_order_preview import (
    OrderPreviewFixture
)

from app.conversation_database import (
    create_conversation_tables
)

from app.conversation_service import (
    ConversationError,
    create_conversation,
    begin_turn,
    get_conversation_history,
    get_running_turn
)

from app.agent_tool_activity import (
    start_tool_event,
    finish_tool_event
)

from app.agent_conversation_service import (
    submit_agent_message,
    build_model_contents,
    AgentTurnPersistenceError
)


class TestAgentConversationService(

    OrderPreviewFixture,

    unittest.TestCase
):

    def setUp(self):

        super().setUp()

        create_conversation_tables()

        self.conversation = create_conversation(
            self.user_id
        )

        self.agent_conversation_id = (
            self.conversation["id"]
        )

        self.config_patch = patch(

            "app.agent_conversation_service."
            "load_ai_config",

            return_value=SimpleNamespace(

                provider="gemini",

                model="gemini-3.5-flash-lite"
            )
        )

        self.config_patch.start()

        self.addCleanup(
            self.config_patch.stop
        )

        self.runner_patch = patch(

            "app.agent_conversation_service."
            "run_read_only_agent",

            new_callable=AsyncMock
        )

        self.runner = self.runner_patch.start()

        self.addCleanup(
            self.runner_patch.stop
        )

        self.runner.return_value = (
            self.make_result("Hello, customer.")
        )


    def make_result(self, text):

        return SimpleNamespace(

            assistant_text=text,

            model_version=(
                "gemini-3.5-flash-lite"
            ),

            input_tokens=20,

            output_tokens=10,

            latency_ms=100
        )


    def submit(
        self,
        text="Find vegetarian food.",
        request_id=None,
        user_id=None
    ):

        return asyncio.run(

            submit_agent_message(

                user_id=(
                    user_id or self.user_id
                ),

                conversation_id=(
                    self.agent_conversation_id
                ),

                user_text=text,

                client_request_id=(
                    request_id or str(uuid4())
                )
            )
        )


    # ==========================================
    # SUCCESSFUL TURN PERSISTENCE
    # ==========================================

    def test_successful_turn_persisted(self):

        result = self.submit()

        self.assertTrue(
            result["created"]
        )

        turn = result["turn"]

        self.assertEqual(
            turn["status"],
            "COMPLETED"
        )

        self.assertEqual(
            turn["assistant_text"],
            "Hello, customer."
        )

        self.assertEqual(
            turn["input_tokens"],
            20
        )

        self.assertEqual(
            turn["output_tokens"],
            10
        )

        self.assertEqual(
            turn["latency_ms"],
            100
        )

        self.runner.assert_awaited_once()


    # ==========================================
    # MULTI-TURN MEMORY
    # ==========================================

    def test_previous_messages_in_context(self):

        self.runner.return_value = (
            self.make_result(
                "Paneer is available."
            )
        )

        self.submit(
            "Find paneer."
        )

        self.runner.return_value = (
            self.make_result(
                "Your new budget is understood."
            )
        )

        self.submit(
            "Keep it under 300 rupees."
        )

        contents = (

            self.runner.await_args

            .kwargs["contents"]
        )

        self.assertEqual(
            len(contents),
            3
        )

        self.assertEqual(

            contents[0]["parts"][0]["text"],

            "Find paneer."
        )

        self.assertEqual(

            contents[1]["parts"][0]["text"],

            "Paneer is available."
        )

        self.assertEqual(

            contents[2]["parts"][0]["text"],

            "Keep it under 300 rupees."
        )


    # ==========================================
    # IDEMPOTENCY
    # ==========================================

    def test_completed_request_not_replayed(self):

        request_id = str(uuid4())

        first = self.submit(
            request_id=request_id
        )

        second = self.submit(
            request_id=request_id
        )

        self.assertFalse(
            second["created"]
        )

        self.assertEqual(

            first["turn"]["id"],

            second["turn"]["id"]
        )

        self.runner.assert_awaited_once()


    def test_request_id_reused_with_other_text(
        self
    ):

        request_id = str(uuid4())

        self.submit(
            "Find paneer.",
            request_id
        )

        with self.assertRaises(
            ConversationError
        ):

            self.submit(
                "Find pizza.",
                request_id
            )

        self.runner.assert_awaited_once()


    def test_running_request_not_replayed(
        self
    ):

        request_id = str(uuid4())

        existing = begin_turn(

            self.user_id,

            self.agent_conversation_id,

            "Find vegetarian food.",

            request_id
        )

        response = self.submit(
            request_id=request_id
        )

        self.assertFalse(
            response["created"]
        )

        self.assertEqual(

            response["turn"]["id"],

            existing["turn"]["id"]
        )

        self.assertEqual(

            response["turn"]["status"],

            "RUNNING"
        )

        self.runner.assert_not_awaited()


    # ==========================================
    # CUSTOMER ISOLATION
    # ==========================================

    def test_other_customer_cannot_submit(self):

        with self.assertRaises(
            ConversationError
        ):

            self.submit(
                user_id=self.other_user_id
            )

        self.runner.assert_not_awaited()


    # ==========================================
    # FAILURE HANDLING
    # ==========================================

    def test_failure_persisted_safely(self):

        self.runner.side_effect = RuntimeError(
            "PRIVATE-INTERNAL-ERROR"
        )

        result = self.submit()

        self.assertEqual(

            result["turn"]["status"],

            "FAILED"
        )

        self.assertEqual(

            result["turn"]["failure_code"],

            "INTERNAL_ERROR"
        )

        self.assertNotIn(

            "PRIVATE-INTERNAL-ERROR",

            str(result)
        )


    def test_failed_request_not_replayed(self):

        request_id = str(uuid4())

        self.runner.side_effect = RuntimeError(
            "AI execution failed."
        )

        first = self.submit(
            request_id=request_id
        )

        second = self.submit(
            request_id=request_id
        )

        self.assertEqual(

            first["turn"]["id"],

            second["turn"]["id"]
        )

        self.assertEqual(

            second["turn"]["status"],

            "FAILED"
        )

        self.assertFalse(
            second["created"]
        )

        self.runner.assert_awaited_once()


    def test_failed_turn_excluded_from_context(
        self
    ):

        self.runner.side_effect = RuntimeError(
            "Temporary failure."
        )

        self.submit(
            "Failed customer request."
        )

        self.runner.side_effect = None

        self.runner.return_value = (
            self.make_result(
                "New request succeeded."
            )
        )

        self.submit(
            "New customer request."
        )

        contents = (

            self.runner.await_args

            .kwargs["contents"]
        )

        self.assertEqual(
            len(contents),
            1
        )

        self.assertEqual(

            contents[0]["parts"][0]["text"],

            "New customer request."
        )


    # ==========================================
    # UNRESOLVED TOOL OPERATIONS
    # ==========================================

    def test_unresolved_tool_preserves_running_turn(
        self
    ):

        request_id = str(uuid4())

        observed_turn_ids = []

        async def failing_agent(**kwargs):

            observed_turn_ids.append(
                kwargs["turn_id"]
            )

            start_tool_event(

                kwargs["user_id"],

                kwargs["conversation_id"],

                kwargs["turn_id"],

                "view_cart"
            )

            raise RuntimeError(
                "Interrupted tool operation."
            )

        self.runner.side_effect = failing_agent

        with self.assertRaises(
            AgentTurnPersistenceError
        ):

            self.submit(
                request_id=request_id
            )

        turn = get_running_turn(

            self.user_id,

            self.agent_conversation_id,

            observed_turn_ids[0]
        )

        self.assertEqual(
            turn["status"],
            "RUNNING"
        )

        duplicate = self.submit(
            request_id=request_id
        )

        self.assertFalse(
            duplicate["created"]
        )

        self.runner.assert_awaited_once()


    # ==========================================
    # TOOL ACTIVITY INTEGRATION
    # ==========================================

    def test_tool_events_returned(self):

        async def agent_with_tool(**kwargs):

            event = start_tool_event(

                kwargs["user_id"],

                kwargs["conversation_id"],

                kwargs["turn_id"],

                "view_cart"
            )

            finish_tool_event(

                kwargs["user_id"],

                kwargs["conversation_id"],

                kwargs["turn_id"],

                event["id"],

                True,

                {"items": []},

                5
            )

            return self.make_result(
                "Your cart is empty."
            )

        self.runner.side_effect = (
            agent_with_tool
        )

        response = self.submit()

        self.assertEqual(

            response["turn"]["status"],

            "COMPLETED"
        )

        self.assertEqual(

            len(response["tool_events"]),

            2
        )


    # ==========================================
    # CONTEXT SIZE LIMIT
    # ==========================================

    def test_context_character_limit(self):

        previous_turns = []

        for index in range(5):

            previous_turns.append({

                "id": str(index),

                "user_id": self.user_id,

                "conversation_id": (
                    self.agent_conversation_id
                ),

                "status": "COMPLETED",

                "user_text": "U" * 4000,

                "assistant_text": "A" * 16000
            })

        current_turn = {

            "id": "current-turn",

            "user_id": self.user_id,

            "conversation_id": (
                self.agent_conversation_id
            ),

            "status": "RUNNING",

            "user_text": "Current question."
        }

        history = {

            "turns": (

                previous_turns

                + [current_turn]
            )
        }

        contents = build_model_contents(

            history,

            current_turn
        )

        self.assertEqual(
            len(contents),
            5
        )

        total_characters = sum(

            len(message["parts"][0]["text"])

            for message in contents
        )

        self.assertLessEqual(

            total_characters,

            48000
        )


    # ==========================================
    # REQUEST CANCELLATION
    # ==========================================

    def test_cancelled_request_persisted(self):

        self.runner.side_effect = (
            asyncio.CancelledError()
        )

        with self.assertRaises(
            asyncio.CancelledError
        ):

            self.submit()

        history = get_conversation_history(

            self.user_id,

            self.agent_conversation_id
        )

        last_turn = history["turns"][-1]

        self.assertEqual(

            last_turn["status"],

            "FAILED"
        )

        self.assertEqual(

            last_turn["failure_code"],

            "REQUEST_CANCELLED"
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
