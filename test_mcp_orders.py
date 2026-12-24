
import asyncio
import unittest

from unittest.mock import (
    patch,
    AsyncMock
)

from mcp.server.fastmcp.exceptions import (
    ToolError
)

from app.cart_service import (
    add_to_cart as service_add_to_cart,
    update_cart_quantity
)

from app.transaction_manager import (
    database_transaction
)

from app.mcp_server import (
    mcp,
    preview_order,
    place_order,
    track_order,
    cancel_order,
    get_order_history
)

from test_order_preview import (
    OrderPreviewFixture
)


class TestMCPOrders(
    OrderPreviewFixture,
    unittest.TestCase
):

    def call_tool(
        self,
        tool,
        *arguments,
        user_id=None,
        **keywords
    ):

        authenticated_user = (
            user_id
            or self.user_id
        )

        with patch(
            "app.mcp_server.get_verified_mcp_user_id",

            new=AsyncMock(
                return_value=authenticated_user
            )
        ):

            return asyncio.run(
                tool(
                    *arguments,
                    **keywords
                )
            )

    def prepare_tool_preview(
        self,
        quantity=1
    ):

        self.prepare_address()

        service_add_to_cart(
            self.user_id,
            "D1",
            quantity
        )

        return self.call_tool(
            preview_order
        )

    def prepare_tool_order(self):

        preview = self.prepare_tool_preview()

        return self.call_tool(
            place_order,

            preview.confirmation_id,

            True
        )

    def count_orders(self):

        with database_transaction() as conn:

            return conn.execute(
                """
                SELECT COUNT(*)
                FROM orders
                WHERE user_id = ?
                """,
                (self.user_id,)
            ).fetchone()[0]

    # ==========================================
    # ORDER PREVIEW
    # ==========================================

    def test_order_preview(self):

        result = self.prepare_tool_preview(2)

        self.assertFalse(
            result.order_placed
        )

        self.assertEqual(
            result.total_price,
            200
        )

        self.assertEqual(
            result.status,
            "AWAITING_CONFIRMATION"
        )

        self.assertEqual(
            self.count_orders(),
            0
        )

    def test_preview_privacy(self):

        result = self.prepare_tool_preview()

        payload = result.model_dump()

        address = payload[
            "delivery_address"
        ]

        self.assertNotIn(
            "phone",
            address
        )

        self.assertNotIn(
            "latitude",
            address
        )

        self.assertNotIn(
            "longitude",
            address
        )

        self.assertNotIn(
            "profile_policy",
            payload
        )

        self.assertNotIn(
            "user_id",
            payload
        )

    # ==========================================
    # ORDER PLACEMENT
    # ==========================================

    def test_valid_order_placement(self):

        result = self.prepare_tool_order()

        self.assertTrue(
            result.order_placed
        )

        self.assertEqual(
            result.status,
            "PLACED"
        )

        self.assertEqual(
            self.count_orders(),
            1
        )

    def test_explicit_confirmation_required(self):

        preview = self.prepare_tool_preview()

        with self.assertRaises(
            ToolError
        ):

            self.call_tool(
                place_order,

                preview.confirmation_id,

                False
            )

        self.assertEqual(
            self.count_orders(),
            0
        )

    def test_invalid_confirmation(self):

        with self.assertRaises(
            ToolError
        ):

            self.call_tool(
                place_order,
                "invalid-confirmation",
                True
            )

        self.assertEqual(
            self.count_orders(),
            0
        )

    def test_duplicate_order_prevented(self):

        preview = self.prepare_tool_preview()

        self.call_tool(
            place_order,

            preview.confirmation_id,

            True
        )

        with self.assertRaises(
            ToolError
        ):

            self.call_tool(
                place_order,

                preview.confirmation_id,

                True
            )

        self.assertEqual(
            self.count_orders(),
            1
        )

    def test_high_value_first_confirmation(self):

        preview = self.prepare_tool_preview(21)

        result = self.call_tool(
            place_order,

            preview.confirmation_id,

            True
        )

        self.assertFalse(
            result.order_placed
        )

        self.assertEqual(
            result.status,
            "AWAITING_ADDITIONAL_CONFIRMATION"
        )

        self.assertTrue(
            result.requires_additional_confirmation
        )

        self.assertIsNotNone(
            result.confirmation_id
        )

        self.assertEqual(
            self.count_orders(),
            0
        )

    def test_high_value_second_confirmation(self):

        preview = self.prepare_tool_preview(21)

        first = self.call_tool(
            place_order,

            preview.confirmation_id,

            True
        )

        second = self.call_tool(
            place_order,

            first.confirmation_id,

            True
        )

        self.assertTrue(
            second.order_placed
        )

        self.assertEqual(
            second.total_price,
            2100
        )

        self.assertEqual(
            self.count_orders(),
            1
        )

    def test_stale_confirmation(self):

        preview = self.prepare_tool_preview()

        update_cart_quantity(
            self.user_id,
            "D1",
            2
        )

        with self.assertRaises(
            ToolError
        ):

            self.call_tool(
                place_order,

                preview.confirmation_id,

                True
            )

    def test_cross_customer_confirmation(self):

        preview = self.prepare_tool_preview()

        with self.assertRaises(
            ToolError
        ):

            self.call_tool(
                place_order,

                preview.confirmation_id,

                True,

                user_id=self.other_user_id
            )

        self.assertEqual(
            self.count_orders(),
            0
        )

    def test_expired_confirmation(self):

        preview = self.prepare_tool_preview()

        with patch(
            "app.order_service.time.time",
            return_value=preview.expires_at
        ):

            with self.assertRaises(
                ToolError
            ):

                self.call_tool(
                    place_order,

                    preview.confirmation_id,

                    True
                )

    # ==========================================
    # ORDER TRACKING
    # ==========================================

    def test_track_order(self):

        order = self.prepare_tool_order()

        result = self.call_tool(
            track_order,

            order.order_id
        )

        self.assertEqual(
            result.order_id,
            order.order_id
        )

        self.assertEqual(
            result.total_price,
            100
        )

        self.assertTrue(
            result.status_history
        )

    def test_delivery_lifecycle(self):

        order = self.prepare_tool_order()

        tracking = self.call_tool(
            track_order,

            order.order_id
        )

        deliver_at = (
            tracking.simulation_schedule[
                "DELIVERED"
            ]
        )

        with patch(
            "app.order_tracking.time.time",
            return_value=deliver_at
        ):

            result = self.call_tool(
                track_order,

                order.order_id
            )

        self.assertEqual(
            result.status,
            "DELIVERED"
        )

        self.assertEqual(
            len(result.status_history),
            5
        )

    # ==========================================
    # ORDER CANCELLATION
    # ==========================================

    def test_cancel_order(self):

        order = self.prepare_tool_order()

        tracking = self.call_tool(
            track_order,

            order.order_id
        )

        with patch(
            "app.order_tracking.time.time",

            return_value=(
                tracking.simulation_schedule[
                    "PLACED"
                ]
            )
        ):

            result = self.call_tool(
                cancel_order,

                order.order_id
            )

        self.assertEqual(
            result.status,
            "CANCELLED"
        )

    def test_late_cancellation_rejected(self):

        order = self.prepare_tool_order()

        tracking = self.call_tool(
            track_order,

            order.order_id
        )

        with patch(
            "app.order_tracking.time.time",

            return_value=(
                tracking.simulation_schedule[
                    "PREPARING"
                ]
            )
        ):

            with self.assertRaises(
                ToolError
            ):

                self.call_tool(
                    cancel_order,

                    order.order_id
                )

    def test_cross_customer_order_security(self):

        order = self.prepare_tool_order()

        for tool in (
            track_order,
            cancel_order
        ):

            with self.subTest(
                tool=tool.__name__
            ):

                with self.assertRaises(
                    ToolError
                ):

                    self.call_tool(
                        tool,

                        order.order_id,

                        user_id=self.other_user_id
                    )

    # ==========================================
    # ORDER HISTORY
    # ==========================================

    def test_order_history_isolation(self):

        self.prepare_tool_order()

        result = self.call_tool(
            get_order_history
        )

        self.assertEqual(
            result.total_orders,
            1
        )

        other_result = self.call_tool(
            get_order_history,

            user_id=self.other_user_id
        )

        self.assertEqual(
            other_result.total_orders,
            0
        )

    # ==========================================
    # MCP TOOL CONTRACT
    # ==========================================

    def test_all_mandatory_tools_registered(self):

        tools = asyncio.run(
            mcp.list_tools()
        )

        required_names = {
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "preview_order",
            "place_order",
            "track_order",
            "cancel_order"
        }

        names = {
            tool.name
            for tool in tools
        }

        self.assertTrue(
            required_names.issubset(
                names
            )
        )

        for tool in tools:

            if tool.name in required_names:

                self.assertIsNotNone(
                    tool.inputSchema
                )

                self.assertIsNotNone(
                    tool.outputSchema
                )

                properties = (
                    tool.inputSchema.get(
                        "properties",
                        {}
                    )
                )

                self.assertNotIn(
                    "user_id",
                    properties
                )

    def test_unauthenticated_order_tools(self):

        requests = (
            (preview_order, ()),
            (
                place_order,
                ("invalid", True)
            ),
            (
                track_order,
                ("invalid",)
            ),
            (
                cancel_order,
                ("invalid",)
            ),
            (
                get_order_history,
                ()
            )
        )

        for tool, arguments in requests:

            with self.subTest(
                tool=tool.__name__
            ):

                with self.assertRaises(
                    ToolError
                ):

                    asyncio.run(
                        tool(*arguments)
                    )


if __name__ == "__main__":

    unittest.main(verbosity=2)
