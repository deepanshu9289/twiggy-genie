
import asyncio
import json
import unittest

from contextlib import asynccontextmanager
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from test_order_preview import (
    OrderPreviewFixture
)

from app.transaction_manager import (
    database_transaction
)

from app.cart_service import (
    get_cart_customer_context
)

from app.profile_service import (
    update_customer_profile_partial
)

from app.conversation_database import (
    create_conversation_tables
)

from app.conversation_service import (
    ConversationError,
    create_conversation,
    begin_turn,
    complete_turn,
    fail_turn
)

from app.agent_tool_activity import (
    start_tool_event,
    finish_tool_event
)

from app.agent_customer_context import (
    AgentCustomerContextError,
    project_customer_preferences,
    load_customer_preferences,
    extract_reference_records,
    load_agent_customer_context,
    attach_context_to_contents
)

from app.agent_reasoning import (
    run_read_only_agent
)


class TestAgentCustomerContext(

    OrderPreviewFixture,

    unittest.TestCase
):

    def setUp(self):

        super().setUp()

        create_conversation_tables()

        self.conversation = create_conversation(
            self.user_id
        )

        self.conversation_id = (
            self.conversation["id"]
        )


    def create_turn(self, text):

        response = begin_turn(

            self.user_id,

            self.conversation_id,

            text,

            str(uuid4())
        )

        return response["turn"]


    def record_tool_result(self, turn):

        event = start_tool_event(

            self.user_id,

            self.conversation_id,

            turn["id"],

            "get_menu"
        )

        finish_tool_event(

            self.user_id,

            self.conversation_id,

            turn["id"],

            event["id"],

            True,

            {

                "restaurant_id": "R1",

                "dish_id": "D1",

                "dish_name": "Paneer Rice"
            },

            10
        )


    # ==========================================
    # REAL SAVED CUSTOMER PREFERENCES
    # ==========================================

    def test_saved_customer_preferences(self):

        update_customer_profile_partial(

            self.user_id,

            {

                "preferred_city": "Delhi",

                "diet": "veg",

                "preferred_budget": 300,

                "max_spice": 2,

                "min_rating": 4
            }
        )

        context = load_customer_preferences(

            self.user_id
        )

        preferences = context["preferences"]

        self.assertEqual(
            preferences["diet"],
            "veg"
        )

        self.assertEqual(
            preferences["preferred_budget"],
            300
        )

        self.assertEqual(
            preferences["max_spice"],
            2
        )

        self.assertEqual(
            preferences["min_rating"],
            4
        )

        self.assertEqual(

            preferences["allowed_diets"],

            ["veg"]
        )


    # ==========================================
    # CUSTOMER DATA PRIVACY
    # ==========================================

    def test_private_customer_fields_excluded(
        self
    ):

        with database_transaction(
            write=True
        ) as conn:

            context = get_cart_customer_context(

                conn,

                self.user_id
            )

        context["default_address"] = {

            "address_line": "PRIVATE_ADDRESS",

            "phone": "PRIVATE_PHONE"
        }

        projected = project_customer_preferences(

            context,

            self.user_id
        )

        serialized = json.dumps(projected)

        self.assertNotIn(

            "PRIVATE_ADDRESS",

            serialized
        )

        self.assertNotIn(

            "PRIVATE_PHONE",

            serialized
        )

        self.assertNotIn(

            self.user_id,

            serialized
        )

        self.assertNotIn(

            "default_address",

            projected
        )


    def test_context_ownership_mismatch(self):

        with database_transaction(
            write=True
        ) as conn:

            context = get_cart_customer_context(

                conn,

                self.user_id
            )

        with self.assertRaises(
            AgentCustomerContextError
        ):

            project_customer_preferences(

                context,

                self.other_user_id
            )


    # ==========================================
    # VERIFIED REFERENCE EXTRACTION
    # ==========================================

    def test_nested_restaurant_and_dish_ids(self):

        result = {

            "restaurants": [

                {

                    "id": "R1",

                    "name": "Restaurant One",

                    "dishes": [

                        {

                            "id": "D1",

                            "name": "Paneer Rice",

                            "price": 100
                        }
                    ]
                }
            ]
        }

        records = extract_reference_records(

            result
        )

        self.assertEqual(

            records[0]["restaurant_id"],

            "R1"
        )

        self.assertEqual(

            records[1]["dish_id"],

            "D1"
        )

        self.assertEqual(

            records[1]["restaurant_id"],

            "R1"
        )

        self.assertNotIn(

            "price",

            records[1]
        )


    def test_unknown_generic_id_ignored(self):

        records = extract_reference_records({

            "unrecognized": {

                "id": "UNKNOWN-ID"
            }
        })

        self.assertEqual(
            records,
            []
        )


    # ==========================================
    # CUSTOMER CONTEXT ATTACHMENT
    # ==========================================

    def test_context_attachment(self):

        contents = [

            {

                "role": "user",

                "parts": [

                    {"text": "Find paneer."}
                ]
            }
        ]

        original = deepcopy(contents)

        enriched = attach_context_to_contents(

            contents,

            {

                "customer": {

                    "preferences": {

                        "diet": "veg"
                    }
                }
            }
        )

        self.assertEqual(

            contents,

            original
        )

        self.assertIn(

            "CUSTOMER_CONTEXT_DATA",

            enriched[-1]["parts"][0]["text"]
        )

        self.assertEqual(

            enriched[-1]["parts"][1]["text"],

            "Find paneer."
        )


    def test_oversized_context_rejected(self):

        contents = [

            {

                "role": "user",

                "parts": [

                    {"text": "Hello"}
                ]
            }
        ]

        with self.assertRaises(
            AgentCustomerContextError
        ):

            attach_context_to_contents(

                contents,

                {"large_value": "X" * 40000}
            )


    # ==========================================
    # REAL HISTORICAL TOOL EVENTS
    # ==========================================

    def test_verified_previous_tool_references(
        self
    ):

        previous_turn = self.create_turn(
            "Show the menu."
        )

        self.record_tool_result(
            previous_turn
        )

        complete_turn(

            self.user_id,

            self.conversation_id,

            previous_turn["id"],

            "Paneer Rice is available.",

            "gemini",

            "gemini-3.5-flash-lite"
        )

        current_turn = self.create_turn(
            "Tell me more about that dish."
        )

        context = load_agent_customer_context(

            self.user_id,

            self.conversation_id,

            current_turn["id"]
        )

        historical = context[
            "historical_references"
        ]

        self.assertTrue(historical)

        self.assertEqual(

            historical[0]["source_tool"],

            "get_menu"
        )

        self.assertEqual(

            historical[0]["references"][0]
            ["dish_id"],

            "D1"
        )

        self.assertTrue(

            historical[0]["historical"]
        )


    def test_failed_turn_references_excluded(
        self
    ):

        failed_turn = self.create_turn(
            "Show menu."
        )

        self.record_tool_result(
            failed_turn
        )

        fail_turn(

            self.user_id,

            self.conversation_id,

            failed_turn["id"],

            "INTERNAL_ERROR"
        )

        current_turn = self.create_turn(
            "Find food."
        )

        context = load_agent_customer_context(

            self.user_id,

            self.conversation_id,

            current_turn["id"]
        )

        self.assertEqual(

            context["historical_references"],

            []
        )


    # ==========================================
    # CROSS-CUSTOMER ACCESS PROTECTION
    # ==========================================

    def test_other_customer_cannot_read_context(
        self
    ):

        current_turn = self.create_turn(
            "Find restaurants."
        )

        with self.assertRaises(
            ConversationError
        ):

            load_agent_customer_context(

                self.other_user_id,

                self.conversation_id,

                current_turn["id"]
            )


    # ==========================================
    # REASONING ENGINE INTEGRATION
    # ==========================================

    def test_live_agent_context_integration(
        self
    ):

        config = SimpleNamespace(
            max_tool_rounds=10
        )

        client = SimpleNamespace(

            user_id=self.user_id,

            discover_tools=AsyncMock(
                return_value=[]
            )
        )

        @asynccontextmanager
        async def fake_mcp_session(**kwargs):

            yield client

        contents = [

            {

                "role": "user",

                "parts": [

                    {"text": "Find food."}
                ]
            }
        ]

        context = {

            "customer": {

                "preferences": {

                    "diet": "veg"
                }
            },

            "historical_references": []
        }

        with patch(

            "app.agent_reasoning.load_ai_config",

            return_value=config

        ), patch(

            "app.agent_reasoning.GeminiProvider"

        ), patch(

            "app.agent_reasoning."
            "load_agent_customer_context",

            return_value=context

        ), patch(

            "app.agent_reasoning."
            "open_agent_mcp_session",

            side_effect=fake_mcp_session

        ), patch(

            "app.agent_reasoning."
            "run_agent_reasoning",

            new_callable=AsyncMock

        ) as reasoning:

            reasoning.return_value = (
                "TEST_RESULT"
            )

            result = asyncio.run(

                run_read_only_agent(

                    user_id=self.user_id,

                    conversation_id=(
                        self.conversation_id
                    ),

                    turn_id="test-turn",

                    contents=contents
                )
            )

        self.assertEqual(

            result,

            "TEST_RESULT"
        )

        reasoning.assert_awaited_once()

        enriched = (

            reasoning.await_args

            .kwargs["contents"]
        )

        self.assertIn(

            "CUSTOMER_CONTEXT_DATA",

            enriched[-1]["parts"][0]["text"]
        )

        self.assertEqual(

            enriched[-1]["parts"][1]["text"],

            "Find food."
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
