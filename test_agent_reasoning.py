
import unittest

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.agent_mcp_client import (
    READ_ONLY_TOOLS,
    MCPToolDefinition
)

from app.agent_reasoning import (
    run_agent_reasoning,
    AgentReasoningLimitError,
    AgentReasoningSecurityError,
    AgentReasoningProtocolError
)


class TestAgentReasoning(
    unittest.IsolatedAsyncioTestCase
):

    def setUp(self):

        self.user_id = "test-customer"

        self.conversation_id = "test-conversation"

        self.turn_id = "test-turn"

        self.client = SimpleNamespace(
            user_id=self.user_id
        )

        self.contents = [
            {
                "role": "user",
                "parts": [
                    {
                        "text": "Find vegetarian food."
                    }
                ]
            }
        ]

        self.tools = [

            MCPToolDefinition(

                name=name,

                description=name,

                input_schema={
                    "type": "object"
                },

                output_schema={
                    "type": "object"
                }
            )

            for name in sorted(READ_ONLY_TOOLS)
        ]

        self.tool_executor = patch(

            "app.agent_reasoning."
            "execute_conversation_tool",

            new_callable=AsyncMock
        )

        self.execute_tool = (
            self.tool_executor.start()
        )

        self.addCleanup(
            self.tool_executor.stop
        )

        self.execute_tool.return_value = {
            "items": [],
            "total_quantity": 0
        }


    def make_response(
        self,
        text="",
        calls=None
    ):

        calls = calls or []

        function_calls = []

        parts = []

        if text:

            parts.append({
                "text": text
            })

        for index, (name, arguments) in enumerate(
            calls,
            start=1
        ):

            call_id = f"call-{index}"

            function_calls.append(

                SimpleNamespace(

                    name=name,

                    arguments=arguments,

                    call_id=call_id
                )
            )

            parts.append({

                "functionCall": {

                    "name": name,

                    "args": arguments,

                    "id": call_id
                },

                "thoughtSignature": (
                    "dGVzdC1zaWduYXR1cmU="
                )
            })

        return SimpleNamespace(

            text=text,

            function_calls=tuple(
                function_calls
            ),

            model_content={

                "role": "model",

                "parts": parts
            },

            model_version=(
                "gemini-3.5-flash-lite"
            ),

            usage=SimpleNamespace(

                input_tokens=10,

                output_tokens=5,

                thinking_tokens=2,

                tool_prompt_tokens=0,

                total_tokens=17,

                reported=True
            )
        )


    def make_provider(self, responses):

        responses = iter(responses)

        recorded_requests = []

        async def generate(**kwargs):

            recorded_requests.append(
                deepcopy(kwargs)
            )

            return next(responses)

        provider = SimpleNamespace(

            generate=AsyncMock(
                side_effect=generate
            ),

            recorded_requests=recorded_requests
        )

        return provider


    async def run_engine(
        self,
        provider,
        max_tool_rounds=10
    ):

        return await run_agent_reasoning(

            provider=provider,

            client=self.client,

            user_id=self.user_id,

            conversation_id=(
                self.conversation_id
            ),

            turn_id=self.turn_id,

            contents=self.contents,

            tool_definitions=self.tools,

            max_tool_rounds=max_tool_rounds
        )


    # ==========================================
    # DIRECT CUSTOMER RESPONSE
    # ==========================================

    async def test_direct_response(self):

        provider = self.make_provider([

            self.make_response(
                text="Which city?"
            )
        ])

        result = await self.run_engine(
            provider
        )

        self.assertEqual(
            result.assistant_text,
            "Which city?"
        )

        self.assertEqual(
            result.tool_calls,
            0
        )

        self.execute_tool.assert_not_awaited()


    # ==========================================
    # SINGLE TOOL EXECUTION
    # ==========================================

    async def test_single_tool_round(self):

        provider = self.make_provider([

            self.make_response(
                calls=[
                    ("view_cart", {})
                ]
            ),

            self.make_response(
                text="Your cart is empty."
            )
        ])

        result = await self.run_engine(
            provider
        )

        self.assertEqual(
            result.model_requests,
            2
        )

        self.assertEqual(
            result.tool_rounds,
            1
        )

        self.assertEqual(
            result.tool_calls,
            1
        )

        self.execute_tool.assert_awaited_once_with(

            self.client,

            self.user_id,

            self.conversation_id,

            self.turn_id,

            "view_cart",

            {}
        )


    # ==========================================
    # MULTIPLE TOOL ROUNDS
    # ==========================================

    async def test_multiple_tool_rounds(self):

        provider = self.make_provider([

            self.make_response(
                calls=[
                    (
                        "search_restaurants",
                        {"city": "Delhi"}
                    )
                ]
            ),

            self.make_response(
                calls=[
                    (
                        "get_menu",
                        {"restaurant_id": "R1"}
                    )
                ]
            ),

            self.make_response(
                text="Here are your options."
            )
        ])

        result = await self.run_engine(
            provider
        )

        self.assertEqual(
            result.model_requests,
            3
        )

        self.assertEqual(
            result.tool_rounds,
            2
        )

        self.assertEqual(
            result.tool_calls,
            2
        )


    async def test_multiple_calls_in_one_round(self):

        provider = self.make_provider([

            self.make_response(
                calls=[
                    ("view_cart", {}),
                    (
                        "get_order_history",
                        {"limit": 5}
                    )
                ]
            ),

            self.make_response(
                text="Here is your account summary."
            )
        ])

        result = await self.run_engine(
            provider
        )

        self.assertEqual(
            result.tool_rounds,
            1
        )

        self.assertEqual(
            result.tool_calls,
            2
        )

        self.assertEqual(
            self.execute_tool.await_count,
            2
        )


    # ==========================================
    # FUNCTION RESPONSE INTEGRITY
    # ==========================================

    async def test_function_result_returned_to_model(
        self
    ):

        provider = self.make_provider([

            self.make_response(
                calls=[
                    ("view_cart", {})
                ]
            ),

            self.make_response(
                text="Your cart is empty."
            )
        ])

        await self.run_engine(provider)

        second_request = (
            provider.recorded_requests[1]
        )

        function_response = (

            second_request["contents"][-1]
            ["parts"][0]
            ["functionResponse"]
        )

        self.assertEqual(

            function_response["name"],

            "view_cart"
        )

        self.assertEqual(

            function_response["id"],

            "call-1"
        )

        self.assertIn(

            "data",

            function_response["response"]
        )


    async def test_thought_signature_preserved(
        self
    ):

        provider = self.make_provider([

            self.make_response(
                calls=[
                    ("view_cart", {})
                ]
            ),

            self.make_response(
                text="Done."
            )
        ])

        await self.run_engine(provider)

        second_request = (
            provider.recorded_requests[1]
        )

        self.assertEqual(

            second_request["contents"][-2]
            ["parts"][0]["thoughtSignature"],

            "dGVzdC1zaWduYXR1cmU="
        )


    async def test_original_history_unchanged(
        self
    ):

        original = deepcopy(
            self.contents
        )

        provider = self.make_provider([

            self.make_response(
                calls=[
                    ("view_cart", {})
                ]
            ),

            self.make_response(
                text="Done."
            )
        ])

        await self.run_engine(provider)

        self.assertEqual(
            self.contents,
            original
        )


    # ==========================================
    # USAGE TRACKING
    # ==========================================

    async def test_cumulative_token_usage(
        self
    ):

        provider = self.make_provider([

            self.make_response(
                calls=[
                    ("view_cart", {})
                ]
            ),

            self.make_response(
                text="Done."
            )
        ])

        result = await self.run_engine(
            provider
        )

        self.assertEqual(
            result.input_tokens,
            20
        )

        self.assertEqual(
            result.output_tokens,
            10
        )

        self.assertEqual(
            result.thinking_tokens,
            4
        )

        self.assertEqual(
            result.total_tokens,
            34
        )

        self.assertTrue(
            result.usage_reported
        )


    # ==========================================
    # SECURITY
    # ==========================================

    async def test_write_tool_rejected(self):

        provider = self.make_provider([

            self.make_response(
                calls=[
                    (
                        "place_order",
                        {"confirm": True}
                    )
                ]
            )
        ])

        with self.assertRaises(
            AgentReasoningSecurityError
        ):

            await self.run_engine(provider)

        self.execute_tool.assert_not_awaited()


    async def test_mixed_unauthorized_batch_rejected(
        self
    ):

        provider = self.make_provider([

            self.make_response(
                calls=[
                    ("view_cart", {}),
                    (
                        "cancel_order",
                        {"order_id": "O1"}
                    )
                ]
            )
        ])

        with self.assertRaises(
            AgentReasoningSecurityError
        ):

            await self.run_engine(provider)

        self.execute_tool.assert_not_awaited()


    async def test_customer_identity_mismatch(
        self
    ):

        self.client.user_id = (
            "another-customer"
        )

        provider = self.make_provider([])

        with self.assertRaises(
            AgentReasoningSecurityError
        ):

            await self.run_engine(provider)

        provider.generate.assert_not_awaited()

        self.execute_tool.assert_not_awaited()


    async def test_missing_required_tools(
        self
    ):

        self.tools = []

        provider = self.make_provider([])

        with self.assertRaises(
            AgentReasoningProtocolError
        ):

            await self.run_engine(provider)

        provider.generate.assert_not_awaited()


    # ==========================================
    # EXECUTION LIMITS
    # ==========================================

    async def test_tool_round_limit(self):

        provider = self.make_provider([

            self.make_response(
                calls=[
                    ("view_cart", {})
                ]
            ),

            self.make_response(
                calls=[
                    ("view_cart", {})
                ]
            )
        ])

        with self.assertRaises(
            AgentReasoningLimitError
        ):

            await self.run_engine(
                provider,
                max_tool_rounds=1
            )

        self.assertEqual(
            self.execute_tool.await_count,
            1
        )


    async def test_total_tool_call_limit(self):

        provider = self.make_provider([

            self.make_response(
                calls=[
                    ("view_cart", {}),
                    ("view_cart", {})
                ]
            )
        ])

        with patch(

            "app.agent_reasoning."
            "MAX_TOTAL_TOOL_CALLS",

            1
        ):

            with self.assertRaises(
                AgentReasoningLimitError
            ):

                await self.run_engine(
                    provider
                )

        self.execute_tool.assert_not_awaited()


    async def test_execution_time_limit(self):

        provider = self.make_provider([])

        with patch(

            "app.agent_reasoning."
            "MAX_AGENT_SECONDS",

            0
        ):

            with self.assertRaises(
                AgentReasoningLimitError
            ):

                await self.run_engine(
                    provider
                )

        provider.generate.assert_not_awaited()


    # ==========================================
    # ERROR HANDLING
    # ==========================================

    async def test_empty_final_answer(self):

        provider = self.make_provider([

            self.make_response(
                text=""
            )
        ])

        with self.assertRaises(
            AgentReasoningProtocolError
        ):

            await self.run_engine(
                provider
            )


    async def test_tool_failure_not_replayed(
        self
    ):

        self.execute_tool.side_effect = (
            RuntimeError(
                "Tool execution failed."
            )
        )

        provider = self.make_provider([

            self.make_response(
                calls=[
                    ("view_cart", {})
                ]
            )
        ])

        with self.assertRaises(RuntimeError):

            await self.run_engine(
                provider
            )

        self.execute_tool.assert_awaited_once()

        self.assertEqual(

            provider.generate.await_count,

            1
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
