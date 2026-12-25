
import asyncio
import socket
import threading
import time
import unittest

from contextlib import contextmanager

from types import SimpleNamespace

from unittest.mock import AsyncMock

import uvicorn

from app.api import app

from app.conversation_database import (
    create_conversation_tables
)

from app.conversation_service import (
    create_conversation,
    begin_turn,
    complete_turn,
    ConversationConflictError
)

from app.agent_tool_activity import (
    list_tool_events
)

from app.agent_mcp_client import (
    APPROVED_TOOLS,
    READ_ONLY_TOOLS,
    MCPToolDefinition,
    AgentMCPClient,
    AgentMCPValidationError,
    AgentMCPAuthorizationError,
    AgentMCPExecutionError,
    validate_mcp_endpoint,
    default_tool_authorization,
    open_agent_mcp_session,
    execute_conversation_tool
)

from test_order_preview import (
    OrderPreviewFixture
)


class TestAgentMCPClient(
    OrderPreviewFixture,
    unittest.TestCase
):

    # ======================================
    # ISOLATED DATABASE SETUP
    # ======================================

    def setUp(self):

        super().setUp()

        create_conversation_tables()

        conversation = create_conversation(
            self.user_id,
            "MCP agent regression"
        )

        self.conversation_id = conversation["id"]

        result = begin_turn(
            self.user_id,
            self.conversation_id,
            "Find vegetarian food",
            "agent-request-1"
        )

        self.turn_id = result["turn"]["id"]

    # ======================================
    # TEMPORARY REAL HTTP SERVER
    # ======================================

    @contextmanager
    def live_endpoint(self):

        listener = socket.socket(
            socket.AF_INET,
            socket.SOCK_STREAM
        )

        listener.bind(
            ("127.0.0.1", 0)
        )

        listener.listen(128)

        port = listener.getsockname()[1]

        configuration = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            lifespan="on",
            log_level="warning"
        )

        server = uvicorn.Server(
            configuration
        )

        thread = threading.Thread(
            target=server.run,
            kwargs={
                "sockets": [listener]
            },
            daemon=True
        )

        thread.start()

        try:

            deadline = (
                time.monotonic() + 20
            )

            while not server.started:

                if not thread.is_alive():

                    self.fail(
                        "Temporary server stopped."
                    )

                if time.monotonic() >= deadline:

                    self.fail(
                        "Temporary server startup timed out."
                    )

                time.sleep(0.05)

            yield (
                f"http://127.0.0.1:{port}/mcp"
            )

        finally:

            server.should_exit = True

            thread.join(timeout=20)

            listener.close()

            self.assertFalse(
                thread.is_alive(),
                "Temporary server failed to stop."
            )

    # ======================================
    # ISOLATED RESPONSE AND FAILURE FIXTURES
    # ======================================

    def create_test_client(
        self,
        tool_name,
        response=None,
        authorization_policy=None
    ):

        session = SimpleNamespace(

            call_tool=AsyncMock(
                return_value=response
            ),

            list_tools=AsyncMock()
        )

        client = AgentMCPClient(

            session=session,

            user_id=self.user_id,

            authorization_policy=(
                authorization_policy
            )
        )

        if tool_name == "add_to_cart":

            properties = {

                "dish_id": {
                    "type": "string"
                },

                "quantity": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 99
                }
            }

            required = ["dish_id"]

        else:

            properties = {}

            required = []

        client._tools = {

            tool_name: MCPToolDefinition(

                name=tool_name,

                description="Isolated test fixture",

                input_schema={

                    "type": "object",

                    "properties": properties,

                    "required": required
                },

                output_schema={

                    "type": "object",

                    "properties": {
                        "total_quantity": {
                            "type": "integer"
                        }
                    },

                    "required": [
                        "total_quantity"
                    ]
                }
            )
        }

        return client, session

    def allow_test_cart_operation(
        self,
        tool_name,
        arguments
    ):

        if tool_name == "add_to_cart":

            return

        default_tool_authorization(
            tool_name,
            arguments
        )

    # ======================================
    # TEST 1 — ENDPOINT SECURITY
    # ======================================

    def test_01_untrusted_endpoints_rejected(self):

        endpoints = (

            "https://untrusted.example/mcp",

            "http://127.0.0.1:8000/other",

            "http://127.0.0.1:8000/mcp?token=secret",

            "http://127.0.0.1:8000/mcp#fragment",

            "http://user:password@127.0.0.1:8000/mcp",

            "file:///mcp"
        )

        for endpoint in endpoints:

            with self.subTest(endpoint=endpoint):

                with self.assertRaises(
                    AgentMCPValidationError
                ):

                    validate_mcp_endpoint(
                        endpoint
                    )

    # ======================================
    # TEST 2 — DEFAULT AUTHORIZATION
    # ======================================

    def test_02_mutations_denied_by_default(self):

        for name in READ_ONLY_TOOLS:

            default_tool_authorization(
                name,
                {}
            )

        for name in (
            APPROVED_TOOLS - READ_ONLY_TOOLS
        ):

            with self.subTest(tool=name):

                with self.assertRaises(
                    AgentMCPAuthorizationError
                ):

                    default_tool_authorization(
                        name,
                        {}
                    )

    # ======================================
    # TEST 3 — UNKNOWN TOOLS AND ARGUMENTS
    # ======================================

    def test_03_unapproved_arguments_rejected(self):

        client, session = self.create_test_client(
            "view_cart"
        )

        with self.assertRaises(
            AgentMCPValidationError
        ):

            client.validate_tool_arguments(
                "unauthorized_tool",
                {}
            )

        with self.assertRaises(
            AgentMCPValidationError
        ):

            client.validate_tool_arguments(
                "view_cart",
                {
                    "user_id": self.other_user_id
                }
            )

        session.call_tool.assert_not_awaited()

    # ======================================
    # TEST 4 — INPUT SCHEMA VALIDATION
    # ======================================

    def test_04_invalid_tool_input_rejected(self):

        client, session = self.create_test_client(
            "add_to_cart"
        )

        invalid_arguments = (

            {},

            {
                "dish_id": "D1",
                "quantity": 0
            },

            {
                "dish_id": "D1",
                "quantity": 100
            },

            {
                "dish_id": "D1",
                "quantity": True
            },

            {
                "dish_id": "D1",
                "quantity": "2"
            }
        )

        for arguments in invalid_arguments:

            with self.subTest(
                arguments=arguments
            ):

                with self.assertRaises(
                    AgentMCPValidationError
                ):

                    client.validate_tool_arguments(
                        "add_to_cart",
                        arguments
                    )

        session.call_tool.assert_not_awaited()

    # ======================================
    # TEST 5 — TOOL DISCOVERY INTEGRITY
    # ======================================

    def test_05_duplicate_tool_discovery_rejected(self):

        client, session = self.create_test_client(
            "view_cart"
        )

        session.list_tools.return_value = (
            SimpleNamespace(
                tools=[
                    SimpleNamespace(
                        name="view_cart"
                    ),
                    SimpleNamespace(
                        name="view_cart"
                    )
                ],
                nextCursor=None
            )
        )

        with self.assertRaises(
            AgentMCPValidationError
        ):

            asyncio.run(
                client.discover_tools()
            )

    # ======================================
    # TEST 6 — READ OPERATION FAILURE
    # ======================================

    def test_06_read_failure_is_recorded(self):

        client, _ = self.create_test_client(

            "view_cart",

            response=SimpleNamespace(
                isError=True,
                structuredContent=None
            )
        )

        with self.assertRaises(
            AgentMCPExecutionError
        ) as captured:

            asyncio.run(
                execute_conversation_tool(
                    client,
                    self.user_id,
                    self.conversation_id,
                    self.turn_id,
                    "view_cart"
                )
            )

        self.assertFalse(
            captured.exception.outcome_unknown
        )

        events = list_tool_events(
            self.user_id,
            self.conversation_id,
            self.turn_id
        )

        self.assertEqual(
            [
                event["event_type"]
                for event in events
            ],
            [
                "STARTED",
                "FAILED"
            ]
        )

    # ======================================
    # TEST 7 — UNCERTAIN COMMERCE FAILURE
    # ======================================

    def test_07_uncertain_mutation_not_replayed(self):

        client, session = self.create_test_client(

            "add_to_cart",

            authorization_policy=(
                self.allow_test_cart_operation
            )
        )

        session.call_tool.side_effect = (
            TimeoutError("Simulated transport interruption")
        )

        with self.assertRaises(
            AgentMCPExecutionError
        ) as captured:

            asyncio.run(
                execute_conversation_tool(
                    client,
                    self.user_id,
                    self.conversation_id,
                    self.turn_id,
                    "add_to_cart",
                    {
                        "dish_id": "D1",
                        "quantity": 1
                    }
                )
            )

        self.assertTrue(
            captured.exception.outcome_unknown
        )

        session.call_tool.assert_awaited_once()

        events = list_tool_events(
            self.user_id,
            self.conversation_id,
            self.turn_id
        )

        self.assertEqual(
            [
                event["event_type"]
                for event in events
            ],
            ["STARTED"]
        )

        with self.assertRaises(
            ConversationConflictError
        ):

            complete_turn(
                self.user_id,
                self.conversation_id,
                self.turn_id,
                "Operation completed.",
                "gemini",
                "test-model"
            )

    # ======================================
    # TEST 8 — OUTPUT SCHEMA VALIDATION
    # ======================================

    def test_08_malformed_mutation_result_rejected(self):

        client, _ = self.create_test_client(

            "add_to_cart",

            response=SimpleNamespace(

                isError=False,

                structuredContent={
                    "total_quantity": "invalid"
                }
            ),

            authorization_policy=(
                self.allow_test_cart_operation
            )
        )

        with self.assertRaises(
            AgentMCPExecutionError
        ) as captured:

            asyncio.run(
                client.call_tool(
                    "add_to_cart",
                    {
                        "dish_id": "D1",
                        "quantity": 1
                    }
                )
            )

        self.assertTrue(
            captured.exception.outcome_unknown
        )

    # ======================================
    # TEST 9 — REAL MCP READ AND AUTHORIZATION
    # ======================================

    def test_09_live_authenticated_read_and_block(self):

        async def journey(endpoint):

            async with open_agent_mcp_session(
                self.user_id,
                endpoint=endpoint
            ) as client:

                definitions = (
                    await client.discover_tools()
                )

                self.assertEqual(
                    {
                        tool.name
                        for tool in definitions
                    },
                    APPROVED_TOOLS
                )

                cart = await execute_conversation_tool(

                    client,

                    self.user_id,

                    self.conversation_id,

                    self.turn_id,

                    "view_cart"
                )

                self.assertEqual(
                    cart["total_quantity"],
                    0
                )

                with self.assertRaises(
                    AgentMCPAuthorizationError
                ):

                    await execute_conversation_tool(

                        client,

                        self.user_id,

                        self.conversation_id,

                        self.turn_id,

                        "add_to_cart",

                        {
                            "dish_id": "D1",
                            "quantity": 1
                        }
                    )

        with self.live_endpoint() as endpoint:

            asyncio.run(
                journey(endpoint)
            )

        events = list_tool_events(
            self.user_id,
            self.conversation_id,
            self.turn_id
        )

        self.assertEqual(

            [
                event["event_type"]
                for event in events
            ],

            [
                "STARTED",
                "SUCCEEDED",
                "BLOCKED"
            ]
        )

    # ======================================
    # TEST 10 — REAL AUTHORIZED CART ISOLATION
    # ======================================

    def test_10_live_authorized_customer_isolation(self):

        self.prepare_address()

        async def journey(endpoint):

            async with open_agent_mcp_session(

                self.user_id,

                authorization_policy=(
                    self.allow_test_cart_operation
                ),

                endpoint=endpoint

            ) as first_client:

                cart = await execute_conversation_tool(

                    first_client,

                    self.user_id,

                    self.conversation_id,

                    self.turn_id,

                    "add_to_cart",

                    {
                        "dish_id": "D1",
                        "quantity": 2
                    }
                )

                self.assertEqual(
                    cart["total_quantity"],
                    2
                )

                with self.assertRaises(
                    AgentMCPAuthorizationError
                ):

                    await execute_conversation_tool(

                        first_client,

                        self.other_user_id,

                        self.conversation_id,

                        self.turn_id,

                        "view_cart"
                    )

                async with open_agent_mcp_session(

                    self.other_user_id,

                    endpoint=endpoint

                ) as second_client:

                    other_cart = (
                        await second_client.call_tool(
                            "view_cart"
                        )
                    )

                    self.assertEqual(
                        other_cart["total_quantity"],
                        0
                    )

                first_cart = (
                    await first_client.call_tool(
                        "view_cart"
                    )
                )

                self.assertEqual(
                    first_cart["total_quantity"],
                    2
                )

        with self.live_endpoint() as endpoint:

            asyncio.run(
                journey(endpoint)
            )


if __name__ == "__main__":

    unittest.main(verbosity=2)
