
import unittest

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api import app

from app.transaction_manager import (
    database_transaction
)

from app.mcp_security import (
    authenticate_mcp_token
)

from app.profile_service import (
    get_customer_profile_with_address
)

from app.eval_service import (
    EvaluationProfile,
    EvaluationRateLimitError,
    create_evaluation_token
)

from app.cart_service import (
    add_to_cart,
    CartConflictError
)

from test_order_preview import (
    OrderPreviewFixture
)


class TestEvaluationToken(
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
                        "E1", "R1", "Egg Rice",
                        "egg", 0, '["eggs"]',
                        100, 2, 15, 4.5
                    ),
                    (
                        "E2", "R1", "Chicken Rice",
                        "nonveg", 0, "[]",
                        100, 2, 15, 4.5
                    )
                ]
            )

    def request_profile(self, **changes):

        payload = {
            "diet": "veg",
            "allergens": [],
            "city": "Delhi",
            "budget": 500
        }

        payload.update(changes)

        return payload

    def issue_token(self, **changes):

        with TestClient(app) as client:

            response = client.post(
                "/api/eval/token",

                json=self.request_profile(
                    **changes
                )
            )

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        result = response.json()

        self.assertEqual(
            set(result.keys()),
            {"token"}
        )

        payload = authenticate_mcp_token(
            result["token"]
        )

        self.assertIsNotNone(payload)

        return payload

    def test_exact_endpoint_contract(self):

        payload = self.issue_token()

        self.assertIn(
            "sub",
            payload
        )

    def test_fresh_customer_per_request(self):

        first = self.issue_token()

        second = self.issue_token()

        self.assertNotEqual(
            first["sub"],
            second["sub"]
        )

    def test_profile_saved_correctly(self):

        payload = self.issue_token(
            allergens=["peanuts"],
            budget=350
        )

        context = (
            get_customer_profile_with_address(
                payload["sub"]
            )
        )

        profile = context["profile"]

        self.assertEqual(
            profile["diet"],
            "veg"
        )

        self.assertEqual(
            profile["preferred_budget"],
            350
        )

        self.assertTrue(
            profile["allergens"]
        )

    def test_synthetic_delivery_address(self):

        payload = self.issue_token()

        context = (
            get_customer_profile_with_address(
                payload["sub"]
            )
        )

        self.assertTrue(
            context["eta_available"]
        )

        self.assertTrue(
            context["has_default_address"]
        )

        self.assertIn(
            "SIMULATION ONLY",

            context["default_address"][
                "address_line1"
            ]
        )

    def test_jain_profile(self):

        payload = self.issue_token(
            diet="jain"
        )

        context = (
            get_customer_profile_with_address(
                payload["sub"]
            )
        )

        self.assertTrue(
            context["profile"]["jain_only"]
        )

    def test_nonvegetarian_profile(self):

        payload = self.issue_token(
            diet="nonveg"
        )

        context = (
            get_customer_profile_with_address(
                payload["sub"]
            )
        )

        self.assertEqual(
            context["profile"]["diet"],
            "nonveg"
        )

    def test_eggetarian_accepts_veg_and_egg(self):

        payload = self.issue_token(
            diet="eggetarian"
        )

        user_id = payload["sub"]

        add_to_cart(
            user_id,
            "D1"
        )

        result = add_to_cart(
            user_id,
            "E1"
        )

        self.assertEqual(
            result["total_items"],
            2
        )

    def test_eggetarian_rejects_nonveg(self):

        payload = self.issue_token(
            diet="eggetarian"
        )

        with self.assertRaises(
            CartConflictError
        ):

            add_to_cart(
                payload["sub"],
                "E2"
            )

    def test_existing_egg_preference_preserved(self):

        from app.profile_service import (
            update_customer_profile_partial
        )

        update_customer_profile_partial(
            self.user_id,
            {"diet": "egg"}
        )

        with self.assertRaises(
            CartConflictError
        ):

            add_to_cart(
                self.user_id,
                "D1"
            )

    def test_invalid_budget(self):

        with TestClient(app) as client:

            response = client.post(
                "/api/eval/token",

                json=self.request_profile(
                    budget=-1
                )
            )

        self.assertEqual(
            response.status_code,
            422
        )

    def test_invalid_diet(self):

        with TestClient(app) as client:

            response = client.post(
                "/api/eval/token",

                json=self.request_profile(
                    diet="invalid"
                )
            )

        self.assertEqual(
            response.status_code,
            422
        )

    def test_unsupported_city(self):

        with TestClient(app) as client:

            response = client.post(
                "/api/eval/token",

                json=self.request_profile(
                    city="Unsupported City"
                )
            )

        self.assertEqual(
            response.status_code,
            422
        )

    def test_identity_injection_rejected(self):

        with TestClient(app) as client:

            response = client.post(
                "/api/eval/token",

                json=self.request_profile(
                    user_id=self.user_id
                )
            )

        self.assertEqual(
            response.status_code,
            422
        )

    def test_rate_limiting(self):

        profile = EvaluationProfile(
            **self.request_profile()
        )

        with patch(
            "app.eval_service.EVAL_CLIENT_HOURLY_LIMIT",
            1
        ):

            create_evaluation_token(
                profile,
                "unique-test-requester"
            )

            with self.assertRaises(
                EvaluationRateLimitError
            ):

                create_evaluation_token(
                    profile,
                    "unique-test-requester"
                )

    def test_evaluation_disabled(self):

        with patch(
            "app.eval_service.EVALUATION_ENABLED",
            False
        ):

            with TestClient(app) as client:

                response = client.post(
                    "/api/eval/token",

                    json=self.request_profile()
                )

        self.assertEqual(
            response.status_code,
            403
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
