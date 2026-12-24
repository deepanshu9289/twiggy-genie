
import unittest

from fastapi.testclient import TestClient

from app.api import app

from app.security import create_access_token

from app.mcp_security import (
    create_mcp_access_token
)

from test_order_preview import (
    OrderPreviewFixture
)


REQUIRED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order"
}


ADDITIONAL_TOOLS = {
    "update_cart_quantity",
    "remove_from_cart",
    "clear_cart",
    "replace_cart_item",
    "get_order_history"
}


class TestMCPTransport(
    OrderPreviewFixture,
    unittest.TestCase
):

    def create_client(self):

        return TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            follow_redirects=False
        )

    def make_headers(self, token=None):

        headers = {
            "Accept": (
                "application/json, text/event-stream"
            ),
            "Content-Type": "application/json"
        }

        if token is not None:

            headers["Authorization"] = (
                f"Bearer {token}"
            )

        return headers

    def initialize_payload(self):

        return {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {
                    "name": "Twiggy Regression Client",
                    "version": "1.0.0"
                }
            }
        }

    def initialize_client(
        self,
        client,
        token
    ):

        headers = self.make_headers(token)

        response = client.post(
            "/mcp",
            headers=headers,
            json=self.initialize_payload()
        )

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        payload = response.json()

        self.assertIn("result", payload)

        headers["MCP-Protocol-Version"] = (
            payload["result"]["protocolVersion"]
        )

        session_id = response.headers.get(
            "Mcp-Session-Id"
        )

        if session_id:

            headers["Mcp-Session-Id"] = (
                session_id
            )

        notification = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "method": "notifications/initialized"
            }
        )

        self.assertEqual(
            notification.status_code,
            202,
            notification.text
        )

        return headers

    def rpc(
        self,
        client,
        headers,
        method,
        params=None
    ):

        payload = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": method
        }

        if params is not None:

            payload["params"] = params

        response = client.post(
            "/mcp",
            headers=headers,
            json=payload
        )

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        body = response.json()

        self.assertNotIn(
            "error",
            body,
            str(body)
        )

        self.assertIn("result", body)

        return body["result"]

    def call_tool(
        self,
        client,
        headers,
        name,
        arguments=None
    ):

        result = self.rpc(
            client,
            headers,
            "tools/call",
            {
                "name": name,
                "arguments": arguments or {}
            }
        )

        self.assertFalse(
            result.get("isError", False),
            str(result)
        )

        return result

    # ======================================
    # AUTHENTICATION TESTS
    # ======================================

    def test_missing_token_rejected(self):

        with self.create_client() as client:

            response = client.post(
                "/mcp",
                headers=self.make_headers(),
                json=self.initialize_payload()
            )

            self.assertEqual(
                response.status_code,
                401
            )

    def test_invalid_token_rejected(self):

        with self.create_client() as client:

            response = client.post(
                "/mcp",
                headers=self.make_headers(
                    "invalid-token"
                ),
                json=self.initialize_payload()
            )

            self.assertEqual(
                response.status_code,
                401
            )

    def test_normal_access_token_rejected(self):

        token = create_access_token(
            self.user_id
        )

        with self.create_client() as client:

            response = client.post(
                "/mcp",
                headers=self.make_headers(token),
                json=self.initialize_payload()
            )

            self.assertEqual(
                response.status_code,
                401
            )

    # ======================================
    # MCP PROTOCOL TESTS
    # ======================================

    def test_valid_mcp_initialization(self):

        token = create_mcp_access_token(
            self.user_id
        )

        with self.create_client() as client:

            headers = self.initialize_client(
                client,
                token
            )

            self.assertIn(
                "MCP-Protocol-Version",
                headers
            )

    def test_all_registered_tools_discoverable(self):

        token = create_mcp_access_token(
            self.user_id
        )

        with self.create_client() as client:

            headers = self.initialize_client(
                client,
                token
            )

            result = self.rpc(
                client,
                headers,
                "tools/list"
            )

            tools = result["tools"]

            names = {
                tool["name"]
                for tool in tools
            }

            self.assertEqual(
                names,
                REQUIRED_TOOLS | ADDITIONAL_TOOLS
            )

            self.assertEqual(len(tools), 13)

            for tool in tools:

                self.assertIn(
                    "inputSchema",
                    tool
                )

                self.assertIn(
                    "outputSchema",
                    tool
                )

    # ======================================
    # CUSTOMER ISOLATION
    # ======================================

    def test_authenticated_cart_isolation(self):

        self.prepare_address()

        first_token = create_mcp_access_token(
            self.user_id
        )

        second_token = create_mcp_access_token(
            self.other_user_id
        )

        with self.create_client() as client:

            first_headers = self.initialize_client(
                client,
                first_token
            )

            second_headers = self.initialize_client(
                client,
                second_token
            )

            self.call_tool(
                client,
                first_headers,
                "add_to_cart",
                {
                    "dish_id": "D1",
                    "quantity": 2
                }
            )

            first_cart = self.call_tool(
                client,
                first_headers,
                "view_cart"
            )

            second_cart = self.call_tool(
                client,
                second_headers,
                "view_cart"
            )

            self.assertEqual(
                first_cart["structuredContent"][
                    "total_quantity"
                ],
                2
            )

            self.assertEqual(
                second_cart["structuredContent"][
                    "total_quantity"
                ],
                0
            )

    # ======================================
    # APPLICATION LIFESPAN
    # ======================================

    def test_repeated_application_startup(self):

        token = create_mcp_access_token(
            self.user_id
        )

        for _ in range(3):

            with self.create_client() as client:

                health = client.get("/health")

                self.assertEqual(
                    health.status_code,
                    200
                )

                headers = self.initialize_client(
                    client,
                    token
                )

                result = self.rpc(
                    client,
                    headers,
                    "tools/list"
                )

                self.assertEqual(
                    len(result["tools"]),
                    13
                )


if __name__ == "__main__":

    unittest.main(verbosity=2)
