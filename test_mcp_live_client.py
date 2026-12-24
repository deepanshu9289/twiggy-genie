
import asyncio
import socket
import threading
import time
import unittest

import httpx
import uvicorn

from mcp import ClientSession

from mcp.client.streamable_http import (
    streamablehttp_client
)

from app.api import app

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


class TestMCPLiveClient(
    OrderPreviewFixture,
    unittest.TestCase
):

    async def call_tool(
        self,
        session,
        name,
        arguments=None
    ):

        result = await session.call_tool(
            name,
            arguments=arguments or {}
        )

        self.assertFalse(
            result.isError,
            str(result.content)
        )

        self.assertIsNotNone(
            result.structuredContent
        )

        return result.structuredContent

    async def run_customer_journey(
        self,
        base_url
    ):

        # ==================================
        # ISSUE REAL EVALUATION ACCESS TOKEN
        # ==================================

        async with httpx.AsyncClient(
            base_url=base_url,
            timeout=15,
            trust_env=False
        ) as client:

            response = await client.post(
                "/api/eval/token",
                json={
                    "diet": "veg",
                    "allergens": [],
                    "city": "Delhi",
                    "budget": 500
                }
            )

            self.assertEqual(
                response.status_code,
                200,
                response.text
            )

            token = response.json()["token"]

            self.assertTrue(token)

        # ==================================
        # OFFICIAL MCP HTTP CLIENT
        # ==================================

        async with streamablehttp_client(
            url=f"{base_url}/mcp",
            headers={
                "Authorization": f"Bearer {token}"
            },
            timeout=20,
            sse_read_timeout=30
        ) as (
            read_stream,
            write_stream,
            _
        ):

            async with ClientSession(
                read_stream,
                write_stream
            ) as session:

                # ==========================
                # MCP INITIALIZATION
                # ==========================

                initialization = (
                    await session.initialize()
                )

                self.assertIsNotNone(
                    initialization
                )

                # ==========================
                # TOOL DISCOVERY
                # ==========================

                tool_response = (
                    await session.list_tools()
                )

                names = {
                    tool.name
                    for tool in tool_response.tools
                }

                self.assertTrue(
                    REQUIRED_TOOLS.issubset(names)
                )

                self.assertEqual(
                    len(names),
                    13
                )

                # ==========================
                # RESTAURANT SEARCH
                # ==========================

                restaurants = await self.call_tool(
                    session,
                    "search_restaurants",
                    {
                        "city": "Delhi",
                        "diet": "veg",
                        "max_price": 500
                    }
                )

                self.assertIsInstance(
                    restaurants,
                    dict
                )

                # ==========================
                # RETRIEVE RESTAURANT MENU
                # ==========================

                menu = await self.call_tool(
                    session,
                    "get_menu",
                    {
                        "restaurant_id": "R1"
                    }
                )

                self.assertIsInstance(
                    menu,
                    dict
                )

                # ==========================
                # VERIFY FRESH CUSTOMER CART
                # ==========================

                cart = await self.call_tool(
                    session,
                    "view_cart"
                )

                self.assertEqual(
                    cart["total_quantity"],
                    0
                )

                # ==========================
                # ADD FOOD TO CART
                # ==========================

                await self.call_tool(
                    session,
                    "add_to_cart",
                    {
                        "dish_id": "D1",
                        "quantity": 2
                    }
                )

                cart = await self.call_tool(
                    session,
                    "view_cart"
                )

                self.assertEqual(
                    cart["total_quantity"],
                    2
                )

                self.assertEqual(
                    cart["subtotal"],
                    200
                )

                # ==========================
                # PREVIEW ORDER
                # ==========================

                preview = await self.call_tool(
                    session,
                    "preview_order"
                )

                confirmation_id = preview.get(
                    "confirmation_id"
                )

                self.assertTrue(
                    confirmation_id
                )

                # ==========================
                # REJECT UNCONFIRMED ORDER
                # ==========================

                unconfirmed = await session.call_tool(
                    "place_order",
                    arguments={
                        "confirmation_id": (
                            confirmation_id
                        ),
                        "confirm": False
                    }
                )

                self.assertTrue(
                    unconfirmed.isError
                )

                # ==========================
                # CREATE NEW VALID PREVIEW
                # ==========================

                preview = await self.call_tool(
                    session,
                    "preview_order"
                )

                # ==========================
                # EXPLICIT TEST CONFIRMATION
                # ==========================

                placement = await self.call_tool(
                    session,
                    "place_order",
                    {
                        "confirmation_id": (
                            preview["confirmation_id"]
                        ),
                        "confirm": True
                    }
                )

                order_id = placement.get(
                    "order_id"
                )

                if not order_id:

                    order = placement.get(
                        "order"
                    )

                    if isinstance(order, dict):

                        order_id = (
                            order.get("order_id")
                            or order.get("id")
                        )

                self.assertTrue(
                    order_id,
                    "Order placement returned no order ID."
                )

                # ==========================
                # TRACK SIMULATED ORDER
                # ==========================

                tracking = await self.call_tool(
                    session,
                    "track_order",
                    {
                        "order_id": order_id
                    }
                )

                self.assertIsInstance(
                    tracking,
                    dict
                )

                # ==========================
                # CANCEL SIMULATED ORDER
                # ==========================

                cancellation = await self.call_tool(
                    session,
                    "cancel_order",
                    {
                        "order_id": order_id
                    }
                )

                self.assertIsInstance(
                    cancellation,
                    dict
                )

                # ==========================
                # VERIFY CART WAS CLEARED
                # ==========================

                final_cart = await self.call_tool(
                    session,
                    "view_cart"
                )

                self.assertEqual(
                    final_cart["total_quantity"],
                    0
                )

                print(
                    "\nPASS: Official MCP client completed "
                    "the authenticated simulated customer journey."
                )

    # ======================================
    # REAL NETWORK INTEGRATION TEST
    # ======================================

    def test_real_mcp_client_customer_journey(self):

        from app.database import get_connection

        conn = get_connection()

        try:

            conn.execute(
                "UPDATE restaurants SET rating = 4.5 WHERE id = ? AND rating IS NULL",
                ("R1",)
            )

            conn.commit()

        finally:

            conn.close()

        listener = socket.socket(
            socket.AF_INET,
            socket.SOCK_STREAM
        )

        listener.bind(
            ("127.0.0.1", 0)
        )

        listener.listen(128)

        port = listener.getsockname()[1]

        base_url = (
            f"http://127.0.0.1:{port}"
        )

        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            lifespan="on",
            log_level="warning"
        )

        server = uvicorn.Server(config)

        server_thread = threading.Thread(
            target=server.run,
            kwargs={
                "sockets": [listener]
            },
            daemon=True
        )

        server_thread.start()

        try:

            deadline = (
                time.monotonic() + 20
            )

            while not server.started:

                if not server_thread.is_alive():

                    self.fail(
                        "Temporary MCP server stopped "
                        "during startup."
                    )

                if time.monotonic() >= deadline:

                    self.fail(
                        "Temporary MCP server startup "
                        "timed out."
                    )

                time.sleep(0.05)

            asyncio.run(
                asyncio.wait_for(
                    self.run_customer_journey(
                        base_url
                    ),
                    timeout=90
                )
            )

        finally:

            server.should_exit = True

            server_thread.join(timeout=20)

            listener.close()

            self.assertFalse(
                server_thread.is_alive(),
                "Temporary MCP server failed to stop."
            )


if __name__ == "__main__":

    unittest.main(verbosity=2)
