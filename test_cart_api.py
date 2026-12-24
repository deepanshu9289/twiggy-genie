
import unittest
import tempfile

from pathlib import Path
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

import app.database as database

from app.api import app

from app.security import create_access_token

from app.order_database import (
    create_cart_order_tables
)

from app.profile_service import (
    update_customer_profile_partial
)

from app.cart_service import (
    add_to_cart,
    view_cart,
    CartValidationError
)


class TestCartAPI(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        original_path = database.DB_PATH

        temp_directory = tempfile.TemporaryDirectory()

        cls.addClassCleanup(
            temp_directory.cleanup
        )

        cls.addClassCleanup(
            setattr,
            database,
            "DB_PATH",
            original_path
        )

        database.DB_PATH = (
            Path(temp_directory.name)
            / "cart_api_test.db"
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
                    (
                        "R1", "Test Restaurant",
                        "Delhi", 1
                    ),
                    (
                        "R2", "Closed Restaurant",
                        "Delhi", 0
                    )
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
                        "veg", 1, "[]", 100, 2, 15, 4.5
                    )
                ]
            )

            conn.commit()

        finally:

            conn.close()

    def setUp(self):

        self.client = TestClient(app)

        self.addCleanup(
            self.client.close
        )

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
                        "Cart Test Customer",
                        user_id + "@example.com",
                        "test-only-password-hash"
                    )
                )

            conn.commit()

        finally:

            conn.close()

        self.headers = self.make_headers(
            self.user_id
        )

        self.other_headers = self.make_headers(
            self.other_user_id
        )

    def make_headers(self, user_id):

        token = create_access_token(
            user_id=user_id
        )

        return {
            "Authorization": f"Bearer {token}"
        }

    def add(self, dish_id="D1", quantity=1):

        return self.client.post(
            "/cart/items",
            headers=self.headers,
            json={
                "dish_id": dish_id,
                "quantity": quantity
            }
        )

    def get_cart(self):

        return self.client.get(
            "/cart",
            headers=self.headers
        )

    # ==========================================
    # AUTHENTICATION
    # ==========================================

    def test_authentication_required(self):

        requests = [
            ("GET", "/cart", None),
            (
                "POST",
                "/cart/items",
                {"dish_id": "D1", "quantity": 1}
            ),
            (
                "PATCH",
                "/cart/items/D1",
                {"quantity": 2}
            ),
            ("DELETE", "/cart/items/D1", None),
            ("DELETE", "/cart", None)
        ]

        for method, url, payload in requests:

            with self.subTest(
                method=method,
                url=url
            ):

                arguments = {}

                if payload is not None:

                    arguments["json"] = payload

                response = self.client.request(
                    method,
                    url,
                    **arguments
                )

                self.assertEqual(
                    response.status_code,
                    401
                )

    def test_invalid_token(self):

        response = self.client.get(
            "/cart",
            headers={
                "Authorization": "Bearer invalid-token"
            }
        )

        self.assertEqual(
            response.status_code,
            401
        )

    # ==========================================
    # CART OPERATIONS
    # ==========================================

    def test_empty_cart(self):

        response = self.get_cart()

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            response.json()["is_empty"]
        )

    def test_add_to_cart(self):

        response = self.add("D1", 2)

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["subtotal"],
            200
        )

    def test_update_quantity(self):

        self.add()

        response = self.client.patch(
            "/cart/items/D1",
            headers=self.headers,
            json={"quantity": 4}
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["subtotal"],
            400
        )

    def test_remove_dish(self):

        self.add()

        response = self.client.delete(
            "/cart/items/D1",
            headers=self.headers
        )

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            response.json()["is_empty"]
        )

    def test_clear_cart(self):

        self.add("D1")
        self.add("D2")

        response = self.client.delete(
            "/cart",
            headers=self.headers
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["total_items"],
            0
        )

    # ==========================================
    # SECURITY
    # ==========================================

    def test_identity_injection(self):

        response = self.client.post(
            "/cart/items",
            headers=self.headers,
            json={
                "dish_id": "D1",
                "quantity": 1,
                "user_id": self.other_user_id
            }
        )

        self.assertEqual(
            response.status_code,
            422
        )

    def test_price_injection(self):

        response = self.client.post(
            "/cart/items",
            headers=self.headers,
            json={
                "dish_id": "D1",
                "quantity": 1,
                "price": 0
            }
        )

        self.assertEqual(
            response.status_code,
            422
        )

    def test_invalid_quantities(self):

        for quantity in (
            0, -1, 100, True,
            False, "2", 1.5, None
        ):

            with self.subTest(quantity=quantity):

                response = self.add(
                    "D1",
                    quantity
                )

                self.assertEqual(
                    response.status_code,
                    422
                )

    def test_unknown_dish(self):

        response = self.add("UNKNOWN")

        self.assertEqual(
            response.status_code,
            404
        )

    def test_customer_isolation(self):

        self.add()

        response = self.client.get(
            "/cart",
            headers=self.other_headers
        )

        self.assertTrue(
            response.json()["is_empty"]
        )

        response = self.client.delete(
            "/cart/items/D1",
            headers=self.other_headers
        )

        self.assertEqual(
            response.status_code,
            404
        )

        response = self.get_cart()

        self.assertEqual(
            response.json()["total_quantity"],
            1
        )

    def test_private_cache_headers(self):

        response = self.get_cart()

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.headers["Cache-Control"],
            "no-store"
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

        response = self.get_cart()

        self.assertEqual(
            response.status_code,
            401
        )

    # ==========================================
    # BUSINESS GUARDRAILS
    # ==========================================

    def test_closed_restaurant_rollback(self):

        before = self.add().json()

        response = self.add("D3")

        self.assertEqual(
            response.status_code,
            409
        )

        after = self.get_cart().json()

        self.assertEqual(
            before["revision"],
            after["revision"]
        )

        self.assertEqual(
            before["items"],
            after["items"]
        )

    def test_diet_guardrail(self):

        update_customer_profile_partial(
            self.user_id,
            {"diet": "veg"}
        )

        response = self.add("D2")

        self.assertEqual(
            response.status_code,
            409
        )

    def test_budget_guardrail(self):

        update_customer_profile_partial(
            self.user_id,
            {"preferred_budget": 150}
        )

        response = self.add("D1", 2)

        self.assertEqual(
            response.status_code,
            409
        )

        self.assertTrue(
            self.get_cart().json()["is_empty"]
        )

    # ==========================================
    # CONCURRENCY
    # ==========================================

    def test_concurrent_cart_additions(self):

        def add_item(_):

            return add_to_cart(
                self.user_id,
                "D1",
                1
            )

        with ThreadPoolExecutor(
            max_workers=8
        ) as executor:

            list(
                executor.map(
                    add_item,
                    range(20)
                )
            )

        cart = view_cart(self.user_id)

        self.assertEqual(
            cart["total_quantity"],
            20
        )

        self.assertEqual(
            cart["subtotal"],
            2000
        )

        self.assertEqual(
            cart["revision"],
            20
        )

    def test_concurrent_quantity_limit(self):

        add_to_cart(
            self.user_id,
            "D1",
            95
        )

        def add_item(_):

            try:

                add_to_cart(
                    self.user_id,
                    "D1",
                    1
                )

                return True

            except CartValidationError:

                return False

        with ThreadPoolExecutor(
            max_workers=8
        ) as executor:

            results = list(
                executor.map(
                    add_item,
                    range(8)
                )
            )

        self.assertEqual(
            sum(results),
            4
        )

        self.assertEqual(
            view_cart(
                self.user_id
            )["total_quantity"],
            99
        )

    def test_concurrent_customer_isolation(self):

        users = (
            [self.user_id] * 10
            + [self.other_user_id] * 10
        )

        def add_item(user_id):

            return add_to_cart(
                user_id,
                "D1",
                1
            )

        with ThreadPoolExecutor(
            max_workers=8
        ) as executor:

            list(
                executor.map(
                    add_item,
                    users
                )
            )

        self.assertEqual(
            view_cart(
                self.user_id
            )["total_quantity"],
            10
        )

        self.assertEqual(
            view_cart(
                self.other_user_id
            )["total_quantity"],
            10
        )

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
