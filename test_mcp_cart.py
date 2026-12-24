
import asyncio
import unittest

from unittest.mock import (
    patch,
    AsyncMock
)

from mcp.server.fastmcp.exceptions import (
    ToolError
)

from app.transaction_manager import (
    database_transaction
)

from app.profile_service import (
    update_customer_profile_partial
)

from app.mcp_server import (
    mcp,
    add_to_cart,
    view_cart,
    update_cart_quantity,
    remove_from_cart,
    clear_cart,
    replace_cart_item
)

from test_order_preview import (
    OrderPreviewFixture
)


class TestMCPCart(
    OrderPreviewFixture,
    unittest.TestCase
):

    @classmethod
    def setUpClass(cls):

        super().setUpClass()

        with database_transaction(
            write=True
        ) as conn:

            conn.executemany(
                """
                INSERT INTO dishes (
                    id,
                    restaurant_id,
                    name,
                    veg_type,
                    jain_friendly,
                    allergens,
                    price,
                    spice_level,
                    prep_minutes,
                    rating
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        "D2",
                        "R1",
                        "Chicken Rice",
                        "nonveg",
                        0,
                        "[]",
                        200,
                        3,
                        20,
                        4.5
                    ),

                    (
                        "D3",
                        "R1",
                        "Vegetable Rice",
                        "veg",
                        1,
                        "[]",
                        150,
                        1,
                        12,
                        4.5
                    )
                ]
            )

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

    # ==========================================
    # BASIC CART OPERATIONS
    # ==========================================

    def test_add_to_cart(self):

        result = self.call_tool(
            add_to_cart,
            "D1",
            2
        )

        self.assertEqual(
            result.total_quantity,
            2
        )

        self.assertEqual(
            result.subtotal,
            200
        )

    def test_view_cart(self):

        self.call_tool(
            add_to_cart,
            "D1"
        )

        result = self.call_tool(
            view_cart
        )

        self.assertEqual(
            result.total_items,
            1
        )

    def test_update_absolute_quantity(self):

        self.call_tool(
            add_to_cart,
            "D1",
            2
        )

        result = self.call_tool(
            update_cart_quantity,
            "D1",
            3
        )

        self.assertEqual(
            result.total_quantity,
            3
        )

        self.assertEqual(
            result.subtotal,
            300
        )

    def test_remove_item(self):

        self.call_tool(
            add_to_cart,
            "D1"
        )

        result = self.call_tool(
            remove_from_cart,
            "D1"
        )

        self.assertTrue(
            result.is_empty
        )

    def test_clear_requires_confirmation(self):

        self.call_tool(
            add_to_cart,
            "D1"
        )

        with self.assertRaises(
            ToolError
        ):

            self.call_tool(
                clear_cart,
                False
            )

        result = self.call_tool(
            view_cart
        )

        self.assertFalse(
            result.is_empty
        )

    def test_confirmed_clear_cart(self):

        self.call_tool(
            add_to_cart,
            "D1"
        )

        result = self.call_tool(
            clear_cart,
            True
        )

        self.assertTrue(
            result.is_empty
        )

    # ==========================================
    # ATOMIC REPLACEMENT
    # ==========================================

    def test_replace_preserves_quantity(self):

        self.call_tool(
            add_to_cart,
            "D1",
            2
        )

        result = self.call_tool(
            replace_cart_item,
            "D1",
            "D3"
        )

        self.assertEqual(
            result.total_items,
            1
        )

        self.assertEqual(
            result.items[0].dish_id,
            "D3"
        )

        self.assertEqual(
            result.total_quantity,
            2
        )

        self.assertEqual(
            result.subtotal,
            300
        )

    def test_replace_with_existing_item(self):

        self.call_tool(
            add_to_cart,
            "D1",
            2
        )

        self.call_tool(
            add_to_cart,
            "D3",
            1
        )

        result = self.call_tool(
            replace_cart_item,
            "D1",
            "D3"
        )

        self.assertEqual(
            result.total_items,
            1
        )

        self.assertEqual(
            result.total_quantity,
            3
        )

        self.assertEqual(
            result.subtotal,
            450
        )

    def test_unsafe_replacement_rolls_back(self):

        update_customer_profile_partial(
            self.user_id,
            {"diet": "veg"}
        )

        before = self.call_tool(
            add_to_cart,
            "D1"
        )

        with self.assertRaises(
            ToolError
        ):

            self.call_tool(
                replace_cart_item,
                "D1",
                "D2"
            )

        after = self.call_tool(
            view_cart
        )

        self.assertEqual(
            before.revision,
            after.revision
        )

        self.assertEqual(
            before.items,
            after.items
        )

    def test_missing_original_item(self):

        with self.assertRaises(
            ToolError
        ):

            self.call_tool(
                replace_cart_item,
                "D1",
                "D3"
            )

    # ==========================================
    # BUSINESS GUARDRAILS
    # ==========================================

    def test_budget_enforcement(self):

        update_customer_profile_partial(
            self.user_id,
            {"preferred_budget": 150}
        )

        with self.assertRaises(
            ToolError
        ):

            self.call_tool(
                add_to_cart,
                "D1",
                2
            )

    def test_diet_enforcement(self):

        update_customer_profile_partial(
            self.user_id,
            {"diet": "veg"}
        )

        with self.assertRaises(
            ToolError
        ):

            self.call_tool(
                add_to_cart,
                "D2"
            )

    def test_allergen_enforcement(self):

        update_customer_profile_partial(
            self.user_id,
            {"allergens": ["peanuts"]}
        )

        with self.assertRaises(
            ToolError
        ):

            self.call_tool(
                add_to_cart,
                "D1"
            )

    def test_invalid_quantities(self):

        for quantity in (
            0, -1, 100, True,
            "2", 1.5, None
        ):

            with self.subTest(
                quantity=quantity
            ):

                with self.assertRaises(
                    ToolError
                ):

                    self.call_tool(
                        add_to_cart,
                        "D1",
                        quantity
                    )

    # ==========================================
    # CUSTOMER SECURITY
    # ==========================================

    def test_customer_cart_isolation(self):

        self.call_tool(
            add_to_cart,
            "D1"
        )

        other_cart = self.call_tool(
            view_cart,
            user_id=self.other_user_id
        )

        self.assertTrue(
            other_cart.is_empty
        )

        original_cart = self.call_tool(
            view_cart
        )

        self.assertFalse(
            original_cart.is_empty
        )

    def test_authentication_required(self):

        with self.assertRaises(
            ToolError
        ):

            asyncio.run(
                view_cart()
            )

    # ==========================================
    # TOOL REGISTRATION AND SCHEMAS
    # ==========================================

    def test_cart_tools_registered(self):

        tools = asyncio.run(
            mcp.list_tools()
        )

        names = {
            tool.name
            for tool in tools
        }

        expected = {
            "add_to_cart",
            "view_cart",
            "update_cart_quantity",
            "remove_from_cart",
            "clear_cart",
            "replace_cart_item"
        }

        self.assertTrue(
            expected.issubset(names)
        )

        for tool in tools:

            if tool.name in expected:

                self.assertIsNotNone(
                    tool.inputSchema
                )

                self.assertIsNotNone(
                    tool.outputSchema
                )

                properties = tool.inputSchema.get(
                    "properties",
                    {}
                )

                self.assertNotIn(
                    "user_id",
                    properties
                )


if __name__ == "__main__":

    unittest.main(verbosity=2)
