
import asyncio
import inspect
import unittest

from concurrent.futures import ThreadPoolExecutor

from unittest.mock import AsyncMock, patch

from test_order_preview import (
    OrderPreviewFixture
)

from app.cart_service import (

    add_to_cart,

    update_cart_quantity,

    remove_from_cart,

    clear_cart,

    replace_cart_item,

    view_cart,

    CartConflictError,

    CartValidationError
)

import app.mcp_server as mcp_server


class TestCartRevisionGuard(

    OrderPreviewFixture,

    unittest.TestCase
):

    def cart(self):

        return view_cart(
            self.user_id
        )


    def prepare_stale_revision(self):

        original_revision = (

            self.cart()["revision"]
        )

        updated = add_to_cart(

            self.user_id,

            "D1",

            1
        )

        self.assertNotEqual(

            updated["revision"],

            original_revision
        )

        return original_revision


    def assert_cart_unchanged(self, before):

        after = self.cart()

        self.assertEqual(

            before["revision"],

            after["revision"]
        )

        self.assertEqual(

            before["items"],

            after["items"]
        )

        self.assertEqual(

            before["total_quantity"],

            after["total_quantity"]
        )


    # ==========================================
    # BACKWARD COMPATIBILITY
    # ==========================================

    def test_legacy_add_to_cart(self):

        result = add_to_cart(

            self.user_id,

            "D1",

            1
        )

        self.assertEqual(

            result["total_quantity"],

            1
        )


    # ==========================================
    # VALID REVISION
    # ==========================================

    def test_add_with_current_revision(self):

        revision = self.cart()["revision"]

        result = add_to_cart(

            self.user_id,

            "D1",

            1,

            expected_revision=revision
        )

        self.assertEqual(

            result["total_quantity"],

            1
        )

        self.assertNotEqual(

            result["revision"],

            revision
        )


    # ==========================================
    # STALE REVISION REJECTION
    # ==========================================

    def test_stale_add_rejected(self):

        stale = self.prepare_stale_revision()

        before = self.cart()

        with self.assertRaises(
            CartConflictError
        ):

            add_to_cart(

                self.user_id,

                "D1",

                1,

                expected_revision=stale
            )

        self.assert_cart_unchanged(before)


    def test_stale_quantity_update_rejected(
        self
    ):

        stale = self.prepare_stale_revision()

        before = self.cart()

        with self.assertRaises(
            CartConflictError
        ):

            update_cart_quantity(

                self.user_id,

                "D1",

                2,

                expected_revision=stale
            )

        self.assert_cart_unchanged(before)


    def test_stale_removal_rejected(self):

        stale = self.prepare_stale_revision()

        before = self.cart()

        with self.assertRaises(
            CartConflictError
        ):

            remove_from_cart(

                self.user_id,

                "D1",

                expected_revision=stale
            )

        self.assert_cart_unchanged(before)


    def test_stale_clear_rejected(self):

        stale = self.prepare_stale_revision()

        before = self.cart()

        with self.assertRaises(
            CartConflictError
        ):

            clear_cart(

                self.user_id,

                expected_revision=stale
            )

        self.assert_cart_unchanged(before)


    def test_stale_replacement_rejected(self):

        stale = self.prepare_stale_revision()

        before = self.cart()

        with self.assertRaises(
            CartConflictError
        ):

            replace_cart_item(

                self.user_id,

                "D1",

                "D2",

                expected_revision=stale
            )

        self.assert_cart_unchanged(before)


    # ==========================================
    # REVISION INPUT VALIDATION
    # ==========================================

    def test_invalid_revisions_rejected(self):

        before = self.cart()

        for revision in (

            -1,

            True,

            False,

            "1",

            1.5
        ):

            with self.subTest(
                revision=revision
            ):

                with self.assertRaises(
                    CartValidationError
                ):

                    add_to_cart(

                        self.user_id,

                        "D1",

                        1,

                        expected_revision=revision
                    )

        self.assert_cart_unchanged(before)


    # ==========================================
    # ATOMIC CONCURRENT EXECUTION
    # ==========================================

    def test_concurrent_same_revision(self):

        revision = self.cart()["revision"]

        def attempt(_):

            try:

                add_to_cart(

                    self.user_id,

                    "D1",

                    1,

                    expected_revision=revision
                )

                return "SUCCEEDED"

            except CartConflictError:

                return "STALE"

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

            results.count("SUCCEEDED"),

            1
        )

        self.assertEqual(

            results.count("STALE"),

            1
        )

        self.assertEqual(

            self.cart()["total_quantity"],

            1
        )


    # ==========================================
    # SUCCESSFUL GUARDED MUTATIONS
    # ==========================================

    def test_current_quantity_update_and_removal(
        self
    ):

        added = add_to_cart(

            self.user_id,

            "D1",

            1
        )

        updated = update_cart_quantity(

            self.user_id,

            "D1",

            2,

            expected_revision=added["revision"]
        )

        self.assertEqual(

            updated["total_quantity"],

            2
        )

        removed = remove_from_cart(

            self.user_id,

            "D1",

            expected_revision=updated["revision"]
        )

        self.assertTrue(

            removed["is_empty"]
        )


    def test_current_revision_clear(self):

        added = add_to_cart(

            self.user_id,

            "D1",

            2
        )

        cleared = clear_cart(

            self.user_id,

            expected_revision=added["revision"]
        )

        self.assertTrue(

            cleared["is_empty"]
        )


    # ==========================================
    # MCP PARAMETER COMPATIBILITY
    # ==========================================

    def test_all_mcp_cart_signatures(self):

        names = (

            "add_to_cart",

            "update_cart_quantity",

            "remove_from_cart",

            "clear_cart",

            "replace_cart_item"
        )

        for name in names:

            with self.subTest(tool=name):

                tool = getattr(

                    mcp_server,

                    name
                )

                signature = inspect.signature(

                    tool
                )

                self.assertIn(

                    "expected_revision",

                    signature.parameters
                )

                self.assertIsNone(

                    signature.parameters[
                        "expected_revision"
                    ].default
                )


    def test_mcp_forwards_expected_revision(self):

        async def verify():

            with patch(

                "app.mcp_server."
                "execute_mcp_cart_operation",

                new_callable=AsyncMock

            ) as operation:

                await mcp_server.add_to_cart(

                    dish_id="D1",

                    quantity=1,

                    expected_revision=7
                )

                self.assertEqual(

                    operation.await_args.args[-1],

                    7
                )

                await mcp_server.update_cart_quantity(

                    dish_id="D1",

                    quantity=2,

                    expected_revision=7
                )

                self.assertEqual(

                    operation.await_args.args[-1],

                    7
                )

                await mcp_server.remove_from_cart(

                    dish_id="D1",

                    expected_revision=7
                )

                self.assertEqual(

                    operation.await_args.args[-1],

                    7
                )

                await mcp_server.clear_cart(

                    confirm=True,

                    expected_revision=7
                )

                self.assertEqual(

                    operation.await_args.args[-1],

                    7
                )

                await mcp_server.replace_cart_item(

                    old_dish_id="D1",

                    new_dish_id="D2",

                    expected_revision=7
                )

                self.assertEqual(

                    operation.await_args.args[-1],

                    7
                )

                self.assertEqual(

                    operation.await_count,

                    5
                )

        asyncio.run(verify())


if __name__ == "__main__":

    unittest.main(verbosity=2)
