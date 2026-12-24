
import unittest
import tempfile

from pathlib import Path
from uuid import uuid4

from unittest.mock import patch

from fastapi.testclient import TestClient

import app.database as database

from app.api import app

from app.security import create_access_token

from app.order_database import (
    create_cart_order_tables
)

from app.address_service import add_address

from app.cart_service import (
    add_to_cart,
    clear_cart,
    update_cart_quantity
)

from app.profile_service import (
    update_customer_profile_partial
)

from app.transaction_manager import (
    database_transaction
)

from app.order_service import (
    preview_order,
    validate_order_confirmation,
    OrderPreviewError,
    OrderConfirmationError,
    OrderConfirmationNotFoundError
)


class OrderPreviewFixture:

    @classmethod
    def setUpClass(cls):

        original_path = database.DB_PATH

        directory = tempfile.TemporaryDirectory()

        cls.addClassCleanup(directory.cleanup)

        cls.addClassCleanup(
            setattr,
            database,
            "DB_PATH",
            original_path
        )

        database.DB_PATH = (
            Path(directory.name)
            / "test_order_preview.db"
        )

        database.create_tables()
        database.create_users_table()
        database.create_customer_profile_tables()

        create_cart_order_tables()

        conn = database.get_connection()

        try:

            conn.execute(
                """
                INSERT INTO restaurants (
                    id, name, city,
                    lat, lng, is_open
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    "R1", "Test Restaurant",
                    "Delhi", 28.6139,
                    77.2090, 1
                )
            )

            conn.execute(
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
                (
                    "D1", "R1", "Paneer Rice",
                    "veg", 1, "[]", 100,
                    2, 15, 4.5
                )
            )

            conn.commit()

        finally:

            conn.close()

    def setUp(self):

        self.user_id = str(uuid4())
        self.other_user_id = str(uuid4())

        conn = database.get_connection()

        try:

            for user_id in (
                self.user_id,
                self.other_user_id
            ):

                conn.execute(
                    """
                    INSERT INTO users (
                        id, full_name,
                        email, password_hash
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        "Test Customer",
                        user_id + "@example.com",
                        "test-only-password-hash"
                    )
                )

            conn.execute(
                """
                UPDATE dishes
                SET price = 100
                WHERE id = 'D1'
                """
            )

            conn.execute(
                """
                UPDATE restaurants
                SET is_open = 1
                WHERE id = 'R1'
                """
            )

            conn.commit()

        finally:

            conn.close()

    def prepare_address(self):

        return add_address(
            self.user_id,
            {
                "label": "Home",
                "recipient_name": "Test Customer",
                "phone": "9876543210",
                "address_line1": "123 Test Street",
                "address_line2": "",
                "landmark": "",
                "city": "Delhi",
                "state": "Delhi",
                "postal_code": "110001",
                "latitude": 28.6139,
                "longitude": 77.2090
            }
        )

    def prepare_preview(self, quantity=1):

        self.prepare_address()

        add_to_cart(
            self.user_id,
            "D1",
            quantity
        )

        return preview_order(
            self.user_id
        )

    def check_confirmation(
        self,
        confirmation_id,
        user_id=None
    ):

        with database_transaction(
            write=True
        ) as conn:

            return validate_order_confirmation(
                conn,
                user_id or self.user_id,
                confirmation_id
            )

class TestOrderPreview(
    OrderPreviewFixture,
    unittest.TestCase
):

    def test_empty_cart(self):

        with self.assertRaises(
            OrderPreviewError
        ):

            preview_order(self.user_id)

    def test_missing_delivery_address(self):

        add_to_cart(
            self.user_id,
            "D1"
        )

        with self.assertRaises(
            OrderPreviewError
        ):

            preview_order(self.user_id)

    def test_successful_preview(self):

        result = self.prepare_preview(2)

        self.assertEqual(
            result["total_price"],
            200
        )

        self.assertEqual(
            result["total_quantity"],
            2
        )

        self.assertEqual(
            result["status"],
            "AWAITING_CONFIRMATION"
        )

        self.assertFalse(
            result["order_placed"]
        )

        self.assertEqual(
            result["eta_minutes"],
            15
        )

    def test_confirmation_expiration_duration(self):

        result = self.prepare_preview()

        self.assertEqual(
            result["expires_at"]
            - result["created_at"],
            300
        )

    def test_valid_confirmation(self):

        result = self.prepare_preview()

        row, snapshot, stage = (
            self.check_confirmation(
                result["confirmation_id"]
            )
        )

        self.assertEqual(stage, "initial")

        self.assertIsNone(row["used_at"])

        self.assertEqual(
            snapshot["total_price"],
            100
        )

    def test_unique_confirmation_ids(self):

        first = self.prepare_preview()

        second = preview_order(
            self.user_id
        )

        self.assertNotEqual(
            first["confirmation_id"],
            second["confirmation_id"]
        )

    def test_expired_confirmation(self):

        result = self.prepare_preview()

        with patch(
            "app.order_service.time.time",
            return_value=result["expires_at"]
        ):

            with self.assertRaises(
                OrderConfirmationError
            ):

                self.check_confirmation(
                    result["confirmation_id"]
                )

    def test_cross_customer_confirmation(self):

        result = self.prepare_preview()

        with self.assertRaises(
            OrderConfirmationNotFoundError
        ):

            self.check_confirmation(
                result["confirmation_id"],
                self.other_user_id
            )

    def test_cart_revision_changed(self):

        result = self.prepare_preview()

        update_cart_quantity(
            self.user_id,
            "D1",
            2
        )

        with self.assertRaises(
            OrderConfirmationError
        ):

            self.check_confirmation(
                result["confirmation_id"]
            )

    def test_cart_cleared(self):

        result = self.prepare_preview()

        clear_cart(self.user_id)

        with self.assertRaises(
            OrderConfirmationError
        ):

            self.check_confirmation(
                result["confirmation_id"]
            )

    def test_price_changed(self):

        result = self.prepare_preview()

        with database_transaction(
            write=True
        ) as conn:

            conn.execute(
                """
                UPDATE dishes
                SET price = 120
                WHERE id = 'D1'
                """
            )

        with self.assertRaises(
            OrderConfirmationError
        ):

            self.check_confirmation(
                result["confirmation_id"]
            )

    def test_restaurant_closed_after_preview(self):

        result = self.prepare_preview()

        with database_transaction(
            write=True
        ) as conn:

            conn.execute(
                """
                UPDATE restaurants
                SET is_open = 0
                WHERE id = 'R1'
                """
            )

        with self.assertRaises(
            OrderConfirmationError
        ):

            self.check_confirmation(
                result["confirmation_id"]
            )

    def test_preferences_changed(self):

        result = self.prepare_preview()

        update_customer_profile_partial(
            self.user_id,
            {"max_spice": 1}
        )

        with self.assertRaises(
            OrderConfirmationError
        ):

            self.check_confirmation(
                result["confirmation_id"]
            )

    def test_high_value_confirmation(self):

        result = self.prepare_preview(21)

        self.assertEqual(
            result["total_price"],
            2100
        )

        self.assertTrue(
            result[
                "requires_additional_confirmation"
            ]
        )

    def test_threshold_exactly_2000(self):

        result = self.prepare_preview(20)

        self.assertFalse(
            result[
                "requires_additional_confirmation"
            ]
        )

    def test_preview_does_not_place_order(self):

        self.prepare_preview()

        with database_transaction() as conn:

            count = conn.execute(
                """
                SELECT COUNT(*)
                FROM orders
                WHERE user_id = ?
                """,
                (self.user_id,)
            ).fetchone()[0]

        self.assertEqual(count, 0)

    def test_api_requires_authentication(self):

        with TestClient(app) as client:

            response = client.post(
                "/orders/preview"
            )

        self.assertEqual(
            response.status_code,
            401
        )

    def test_authenticated_preview_api(self):

        self.prepare_address()

        add_to_cart(
            self.user_id,
            "D1"
        )

        token = create_access_token(
            user_id=self.user_id
        )

        with TestClient(app) as client:

            response = client.post(
                "/orders/preview",
                headers={
                    "Authorization": f"Bearer {token}"
                }
            )

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertFalse(
            response.json()["order_placed"]
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
