
import tempfile
import unittest

from pathlib import Path
from uuid import uuid4

import app.database as database

from app.order_database import (
    create_cart_order_tables
)

from app.cart_service import (
    add_to_cart,
    view_cart,
    update_cart_quantity,
    remove_from_cart,
    clear_cart,
    CartValidationError,
    CartItemNotFoundError,
    CartConflictError
)

from app.profile_service import (
    update_customer_profile_partial,
    InactiveProfileCustomerError
)


class TestCartService(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.original_path = database.DB_PATH

        cls.temp_directory = (
            tempfile.TemporaryDirectory()
        )

        cls.addClassCleanup(
            cls.temp_directory.cleanup
        )

        cls.addClassCleanup(
            setattr,
            database,
            "DB_PATH",
            cls.original_path
        )

        database.DB_PATH = (
            Path(cls.temp_directory.name)
            / "test_cart.db"
        )

        database.create_tables()
        database.create_users_table()
        database.create_customer_profile_tables()

        create_cart_order_tables()

        conn = database.get_connection()

        try:

            conn.executemany(
                """
                INSERT INTO restaurants (
                    id, name, city, is_open
                )
                VALUES (?, ?, ?, ?)
                """,
                [
                    ("R1", "Test Restaurant", "Delhi", 1),
                    ("R2", "Closed Restaurant", "Delhi", 0),
                    ("R3", "Mumbai Restaurant", "Mumbai", 1)
                ]
            )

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
                        "D1", "R1", "Paneer Rice",
                        "veg", 1, "[]", 100, 2, 15, 4.5
                    ),
                    (
                        "D2", "R1", "Chicken Rice",
                        "nonveg", 0, "[]", 200, 3, 20, 4.2
                    ),
                    (
                        "D3", "R2", "Closed Dish",
                        "veg", 1, "[]", 100, 1, 10, 4.0
                    ),
                    (
                        "D4", "R1", "Spicy Paneer",
                        "veg", 0, "[]", 150, 5, 20, 4.4
                    ),
                    (
                        "D5", "R3", "Mumbai Rice",
                        "veg", 1, "[]", 100, 2, 15, 4.5
                    ),
                    (
                        "D6", "R1", "Peanut Rice",
                        "veg", 0, '["peanuts"]',
                        100, 2, 15, 4.5
                    )
                ]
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
                        id,
                        full_name,
                        email,
                        password_hash
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        "Test Customer",
                        user_id + "@example.com",
                        "test-only-hash"
                    )
                )

            conn.commit()

        finally:

            conn.close()

    def test_empty_cart(self):

        cart = view_cart(self.user_id)

        self.assertTrue(cart["is_empty"])
        self.assertEqual(cart["subtotal"], 0)

    def test_add_dish(self):

        cart = add_to_cart(
            self.user_id, "D1"
        )

        self.assertEqual(cart["total_quantity"], 1)
        self.assertEqual(cart["subtotal"], 100)

    def test_add_existing_dish(self):

        add_to_cart(self.user_id, "D1", 2)

        cart = add_to_cart(
            self.user_id, "D1", 3
        )

        self.assertEqual(cart["total_items"], 1)
        self.assertEqual(cart["total_quantity"], 5)
        self.assertEqual(cart["subtotal"], 500)

    def test_update_quantity(self):

        add_to_cart(self.user_id, "D1")

        cart = update_cart_quantity(
            self.user_id, "D1", 4
        )

        self.assertEqual(cart["subtotal"], 400)

    def test_remove_dish(self):

        add_to_cart(self.user_id, "D1")

        cart = remove_from_cart(
            self.user_id, "D1"
        )

        self.assertTrue(cart["is_empty"])

    def test_clear_cart(self):

        add_to_cart(self.user_id, "D1")
        add_to_cart(self.user_id, "D2")

        cart = clear_cart(self.user_id)

        self.assertTrue(cart["is_empty"])
        self.assertEqual(cart["subtotal"], 0)

    def test_invalid_quantities(self):

        invalid_quantities = [
            0, -1, 100, True, False,
            1.5, "2", None
        ]

        for quantity in invalid_quantities:

            with self.subTest(quantity=quantity):

                with self.assertRaises(
                    CartValidationError
                ):

                    add_to_cart(
                        self.user_id,
                        "D1",
                        quantity
                    )

    def test_quantity_overflow(self):

        add_to_cart(self.user_id, "D1", 99)

        with self.assertRaises(CartValidationError):

            add_to_cart(self.user_id, "D1", 1)

        self.assertEqual(
            view_cart(self.user_id)["total_quantity"],
            99
        )

    def test_unknown_dish(self):

        with self.assertRaises(
            CartItemNotFoundError
        ):

            add_to_cart(
                self.user_id,
                "NONEXISTENT"
            )

    def test_closed_restaurant(self):

        with self.assertRaises(CartConflictError):

            add_to_cart(self.user_id, "D3")

        self.assertTrue(
            view_cart(self.user_id)["is_empty"]
        )

    def test_customer_isolation(self):

        add_to_cart(self.user_id, "D1")

        self.assertTrue(
            view_cart(self.other_user_id)["is_empty"]
        )

        with self.assertRaises(
            CartItemNotFoundError
        ):

            remove_from_cart(
                self.other_user_id,
                "D1"
            )

        self.assertEqual(
            view_cart(self.user_id)["total_quantity"],
            1
        )

    def test_vegetarian_safety(self):

        update_customer_profile_partial(
            self.user_id,
            {"diet": "veg"}
        )

        with self.assertRaises(CartConflictError):

            add_to_cart(self.user_id, "D2")

    def test_jain_safety(self):

        update_customer_profile_partial(
            self.user_id,
            {"diet": "veg", "jain_only": True}
        )

        with self.assertRaises(CartConflictError):

            add_to_cart(self.user_id, "D4")

    def test_spice_safety(self):

        update_customer_profile_partial(
            self.user_id,
            {"max_spice": 2}
        )

        with self.assertRaises(CartConflictError):

            add_to_cart(self.user_id, "D4")

    def test_city_restriction(self):

        update_customer_profile_partial(
            self.user_id,
            {"preferred_city": "Delhi"}
        )

        with self.assertRaises(CartConflictError):

            add_to_cart(self.user_id, "D5")

    def test_mixed_city_restriction(self):

        add_to_cart(self.user_id, "D1")

        with self.assertRaises(CartConflictError):

            add_to_cart(self.user_id, "D5")

        self.assertEqual(
            view_cart(self.user_id)["total_items"],
            1
        )

    def test_allergen_conflict(self):

        update_customer_profile_partial(
            self.user_id,
            {"allergens": ["peanuts"]}
        )

        with self.assertRaises(CartConflictError):

            add_to_cart(self.user_id, "D6")

    def test_unverified_allergen_information(self):

        update_customer_profile_partial(
            self.user_id,
            {"allergens": ["peanuts"]}
        )

        with self.assertRaises(CartConflictError):

            add_to_cart(self.user_id, "D1")

    def test_budget_enforcement(self):

        update_customer_profile_partial(
            self.user_id,
            {"preferred_budget": 250}
        )

        add_to_cart(self.user_id, "D1", 2)

        with self.assertRaises(CartConflictError):

            add_to_cart(self.user_id, "D1")

        self.assertEqual(
            view_cart(self.user_id)["subtotal"],
            200
        )

    def test_minimum_rating(self):

        update_customer_profile_partial(
            self.user_id,
            {"min_rating": 4.8}
        )

        with self.assertRaises(CartConflictError):

            add_to_cart(self.user_id, "D1")

    def test_revision_tracking(self):

        before = view_cart(self.user_id)

        after = add_to_cart(
            self.user_id, "D1"
        )

        self.assertGreater(
            after["revision"],
            before["revision"]
        )

        updated = update_cart_quantity(
            self.user_id, "D1", 2
        )

        self.assertGreater(
            updated["revision"],
            after["revision"]
        )

    def test_transaction_rollback(self):

        before = add_to_cart(
            self.user_id, "D1"
        )

        with self.assertRaises(CartConflictError):

            add_to_cart(self.user_id, "D3")

        after = view_cart(self.user_id)

        self.assertEqual(
            before["revision"],
            after["revision"]
        )

        self.assertEqual(
            before["items"],
            after["items"]
        )

    def test_profile_change_revalidation(self):

        add_to_cart(self.user_id, "D2")

        update_customer_profile_partial(
            self.user_id,
            {"diet": "veg"}
        )

        cart = view_cart(self.user_id)

        self.assertFalse(cart["is_valid"])
        self.assertTrue(cart["issues"])

        repaired = remove_from_cart(
            self.user_id, "D2"
        )

        self.assertTrue(repaired["is_empty"])

    def test_high_value_cart(self):

        cart = add_to_cart(
            self.user_id, "D1", 21
        )

        self.assertTrue(
            cart["requires_additional_confirmation"]
        )

    def test_inactive_customer(self):

        conn = database.get_connection()

        try:

            conn.execute(
                """
                UPDATE users
                SET is_active = 0
                WHERE id = ?
                """,
                (self.user_id,)
            )

            conn.commit()

        finally:

            conn.close()

        with self.assertRaises(
            InactiveProfileCustomerError
        ):

            view_cart(self.user_id)

    def test_database_integrity(self):

        conn = database.get_connection()

        try:

            self.assertEqual(
                conn.execute(
                    "PRAGMA integrity_check"
                ).fetchone()[0],
                "ok"
            )

            self.assertEqual(
                conn.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall(),
                []
            )

        finally:

            conn.close()


if __name__ == "__main__":

    unittest.main(verbosity=2)
