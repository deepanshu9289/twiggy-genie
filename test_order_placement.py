
import sqlite3
import unittest

from unittest.mock import patch

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.api import app

from app.security import create_access_token

from app.transaction_manager import (
    database_transaction
)

from app.cart_service import (
    view_cart,
    update_cart_quantity
)

from app.order_service import (
    preview_order,
    place_order,
    OrderConfirmationError,
    OrderConfirmationNotFoundError
)

from test_order_preview import OrderPreviewFixture


class TestOrderPlacement(
    OrderPreviewFixture,
    unittest.TestCase
):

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

    def make_headers(self):

        token = create_access_token(
            user_id=self.user_id
        )

        return {
            "Authorization": f"Bearer {token}"
        }

    # ==========================================
    # NORMAL ORDER PLACEMENT
    # ==========================================

    def test_successful_order(self):

        preview = self.prepare_preview(2)

        result = place_order(
            self.user_id,
            preview["confirmation_id"],
            True
        )

        self.assertTrue(
            result["order_placed"]
        )

        self.assertEqual(
            result["status"],
            "PLACED"
        )

        self.assertEqual(
            result["total_price"],
            200
        )

        self.assertEqual(
            self.count_orders(),
            1
        )

        self.assertTrue(
            view_cart(
                self.user_id
            )["is_empty"]
        )

        with database_transaction() as conn:

            items = conn.execute(
                """
                SELECT *
                FROM order_items
                WHERE order_id = ?
                """,
                (result["order_id"],)
            ).fetchall()

            events = conn.execute(
                """
                SELECT status
                FROM order_status_events
                WHERE order_id = ?
                """,
                (result["order_id"],)
            ).fetchall()

        self.assertEqual(len(items), 1)

        self.assertEqual(
            items[0]["quantity"],
            2
        )

        self.assertEqual(
            items[0]["unit_price"],
            100
        )

        self.assertEqual(len(events), 1)

        self.assertEqual(
            events[0]["status"],
            "PLACED"
        )

    def test_explicit_confirmation_required(self):

        preview = self.prepare_preview()

        for value in (
            False, None, 1, "true", "yes"
        ):

            with self.subTest(value=value):

                with self.assertRaises(
                    OrderConfirmationError
                ):

                    place_order(
                        self.user_id,
                        preview["confirmation_id"],
                        value
                    )

        self.assertEqual(
            self.count_orders(),
            0
        )

        # Rejected approvals must not consume
        # the valid confirmation.

        self.check_confirmation(
            preview["confirmation_id"]
        )

    def test_invalid_confirmation_id(self):

        with self.assertRaises(
            OrderConfirmationNotFoundError
        ):

            place_order(
                self.user_id,
                "invalid",
                True
            )

    def test_confirmation_replay(self):

        preview = self.prepare_preview()

        place_order(
            self.user_id,
            preview["confirmation_id"],
            True
        )

        with self.assertRaises(
            OrderConfirmationError
        ):

            place_order(
                self.user_id,
                preview["confirmation_id"],
                True
            )

        self.assertEqual(
            self.count_orders(),
            1
        )

    def test_cross_customer_placement(self):

        preview = self.prepare_preview()

        with self.assertRaises(
            OrderConfirmationNotFoundError
        ):

            place_order(
                self.other_user_id,
                preview["confirmation_id"],
                True
            )

        self.assertEqual(
            self.count_orders(),
            0
        )

    def test_expired_confirmation(self):

        preview = self.prepare_preview()

        with patch(
            "app.order_service.time.time",
            return_value=preview["expires_at"]
        ):

            with self.assertRaises(
                OrderConfirmationError
            ):

                place_order(
                    self.user_id,
                    preview["confirmation_id"],
                    True
                )

        self.assertEqual(
            self.count_orders(),
            0
        )

    def test_stale_cart_confirmation(self):

        preview = self.prepare_preview()

        update_cart_quantity(
            self.user_id,
            "D1",
            2
        )

        with self.assertRaises(
            OrderConfirmationError
        ):

            place_order(
                self.user_id,
                preview["confirmation_id"],
                True
            )

        self.assertEqual(
            self.count_orders(),
            0
        )

    # ==========================================
    # HIGH-VALUE ORDER SAFETY
    # ==========================================

    def test_high_value_first_confirmation(self):

        preview = self.prepare_preview(21)

        result = place_order(
            self.user_id,
            preview["confirmation_id"],
            True
        )

        self.assertFalse(
            result["order_placed"]
        )

        self.assertEqual(
            result["status"],
            "AWAITING_ADDITIONAL_CONFIRMATION"
        )

        self.assertNotEqual(
            result["confirmation_id"],
            preview["confirmation_id"]
        )

        self.assertEqual(
            self.count_orders(),
            0
        )

        self.assertFalse(
            view_cart(
                self.user_id
            )["is_empty"]
        )

    def test_high_value_second_confirmation(self):

        preview = self.prepare_preview(21)

        first = place_order(
            self.user_id,
            preview["confirmation_id"],
            True
        )

        result = place_order(
            self.user_id,
            first["confirmation_id"],
            True
        )

        self.assertTrue(
            result["order_placed"]
        )

        self.assertEqual(
            result["total_price"],
            2100
        )

        self.assertEqual(
            self.count_orders(),
            1
        )

    def test_high_value_original_id_replay(self):

        preview = self.prepare_preview(21)

        place_order(
            self.user_id,
            preview["confirmation_id"],
            True
        )

        with self.assertRaises(
            OrderConfirmationError
        ):

            place_order(
                self.user_id,
                preview["confirmation_id"],
                True
            )

        self.assertEqual(
            self.count_orders(),
            0
        )

    def test_high_value_second_expiry(self):

        preview = self.prepare_preview(21)

        second = place_order(
            self.user_id,
            preview["confirmation_id"],
            True
        )

        self.assertLessEqual(
            second["expires_at"],
            preview["expires_at"]
        )

        with patch(
            "app.order_service.time.time",
            return_value=second["expires_at"]
        ):

            with self.assertRaises(
                OrderConfirmationError
            ):

                place_order(
                    self.user_id,
                    second["confirmation_id"],
                    True
                )

        self.assertEqual(
            self.count_orders(),
            0
        )

    def test_exactly_2000_single_confirmation(self):

        preview = self.prepare_preview(20)

        result = place_order(
            self.user_id,
            preview["confirmation_id"],
            True
        )

        self.assertTrue(
            result["order_placed"]
        )

    # ==========================================
    # CONCURRENCY
    # ==========================================

    def test_concurrent_duplicate_placement(self):

        preview = self.prepare_preview()

        def attempt_order(_):

            try:

                result = place_order(
                    self.user_id,
                    preview["confirmation_id"],
                    True
                )

                return result["order_placed"]

            except OrderConfirmationError:

                return False

        with ThreadPoolExecutor(
            max_workers=8
        ) as executor:

            results = list(
                executor.map(
                    attempt_order,
                    range(8)
                )
            )

        self.assertEqual(
            sum(results),
            1
        )

        self.assertEqual(
            self.count_orders(),
            1
        )

    # ==========================================
    # TRANSACTION ROLLBACK
    # ==========================================

    def test_failed_order_rolls_back_everything(self):

        preview = self.prepare_preview()

        with database_transaction(
            write=True
        ) as conn:

            conn.execute(
                """
                CREATE TRIGGER
                trg_test_order_item_failure

                BEFORE INSERT ON order_items

                BEGIN

                    SELECT RAISE(
                        ABORT,
                        'Forced test failure'
                    );

                END
                """
            )

        try:

            with self.assertRaises(
                sqlite3.IntegrityError
            ):

                place_order(
                    self.user_id,
                    preview["confirmation_id"],
                    True
                )

            self.assertEqual(
                self.count_orders(),
                0
            )

            self.assertFalse(
                view_cart(
                    self.user_id
                )["is_empty"]
            )

            # Confirmation must still be usable,
            # because the transaction rolled back.

            self.check_confirmation(
                preview["confirmation_id"]
            )

        finally:

            with database_transaction(
                write=True
            ) as conn:

                conn.execute(
                    """
                    DROP TRIGGER IF EXISTS
                    trg_test_order_item_failure
                    """
                )

        result = place_order(
            self.user_id,
            preview["confirmation_id"],
            True
        )

        self.assertTrue(
            result["order_placed"]
        )

    def test_multiple_previews_one_order(self):

        first = self.prepare_preview()

        second = preview_order(
            self.user_id
        )

        place_order(
            self.user_id,
            first["confirmation_id"],
            True
        )

        with self.assertRaises(
            OrderConfirmationError
        ):

            place_order(
                self.user_id,
                second["confirmation_id"],
                True
            )

        self.assertEqual(
            self.count_orders(),
            1
        )

    # ==========================================
    # PROTECTED API
    # ==========================================

    def test_api_requires_authentication(self):

        with TestClient(app) as client:

            response = client.post(
                "/orders/place",
                json={
                    "confirmation_id": "invalid",
                    "confirm": True
                }
            )

        self.assertEqual(
            response.status_code,
            401
        )

    def test_api_rejects_injected_price(self):

        preview = self.prepare_preview()

        with TestClient(app) as client:

            response = client.post(
                "/orders/place",
                headers=self.make_headers(),
                json={
                    "confirmation_id": (
                        preview["confirmation_id"]
                    ),
                    "confirm": True,
                    "total_price": 0,
                    "user_id": self.other_user_id
                }
            )

        self.assertEqual(
            response.status_code,
            422
        )

        self.assertEqual(
            self.count_orders(),
            0
        )

    def test_authenticated_order_placement(self):

        preview = self.prepare_preview()

        with TestClient(app) as client:

            response = client.post(
                "/orders/place",
                headers=self.make_headers(),
                json={
                    "confirmation_id": (
                        preview["confirmation_id"]
                    ),
                    "confirm": True
                }
            )

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertTrue(
            response.json()["order_placed"]
        )

        self.assertEqual(
            self.count_orders(),
            1
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
