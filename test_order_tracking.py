
import unittest

from unittest.mock import patch

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.api import app

from app.security import create_access_token

from app.transaction_manager import (
    database_transaction
)

from app.order_service import place_order

from app.order_tracking import (
    track_order,
    get_order_history,
    cancel_order,
    advance_due_orders,
    OrderNotFoundError,
    OrderCancellationError,
    OrderTrackingValidationError
)

from test_order_preview import OrderPreviewFixture


class TestOrderTracking(
    OrderPreviewFixture,
    unittest.TestCase
):

    def place_test_order(self):

        preview = self.prepare_preview()

        result = place_order(
            self.user_id,
            preview["confirmation_id"],
            True
        )

        return track_order(
            self.user_id,
            result["order_id"]
        )

    def make_headers(self):

        token = create_access_token(
            user_id=self.user_id
        )

        return {
            "Authorization": f"Bearer {token}"
        }

    def track_at(self, order, status):

        timestamp = order[
            "simulation_schedule"
        ][status]

        with patch(
            "app.order_tracking.time.time",
            return_value=timestamp
        ):

            return track_order(
                self.user_id,
                order["order_id"]
            )

    # ==========================================
    # LIFECYCLE TESTS
    # ==========================================

    def test_initial_order_status(self):

        order = self.place_test_order()

        result = self.track_at(
            order,
            "PLACED"
        )

        self.assertEqual(
            result["status"],
            "PLACED"
        )

        self.assertTrue(
            result["can_cancel"]
        )

    def test_accepted_status(self):

        order = self.place_test_order()

        result = self.track_at(
            order,
            "ACCEPTED"
        )

        self.assertEqual(
            result["status"],
            "ACCEPTED"
        )

    def test_preparing_status(self):

        order = self.place_test_order()

        result = self.track_at(
            order,
            "PREPARING"
        )

        self.assertEqual(
            result["status"],
            "PREPARING"
        )

        self.assertFalse(
            result["can_cancel"]
        )

    def test_out_for_delivery_status(self):

        order = self.place_test_order()

        result = self.track_at(
            order,
            "OUT_FOR_DELIVERY"
        )

        self.assertEqual(
            result["status"],
            "OUT_FOR_DELIVERY"
        )

    def test_delivered_status(self):

        order = self.place_test_order()

        result = self.track_at(
            order,
            "DELIVERED"
        )

        self.assertEqual(
            result["status"],
            "DELIVERED"
        )

        self.assertTrue(
            result["is_terminal"]
        )

    def test_missed_transitions_recovered(self):

        order = self.place_test_order()

        result = self.track_at(
            order,
            "DELIVERED"
        )

        statuses = [
            event["status"]
            for event in result["status_history"]
        ]

        self.assertEqual(
            statuses,
            [
                "PLACED",
                "ACCEPTED",
                "PREPARING",
                "OUT_FOR_DELIVERY",
                "DELIVERED"
            ]
        )

    def test_no_duplicate_status_events(self):

        order = self.place_test_order()

        self.track_at(
            order,
            "DELIVERED"
        )

        result = self.track_at(
            order,
            "DELIVERED"
        )

        self.assertEqual(
            len(result["status_history"]),
            5
        )

    # ==========================================
    # CANCELLATION
    # ==========================================

    def test_cancel_placed_order(self):

        order = self.place_test_order()

        with patch(
            "app.order_tracking.time.time",
            return_value=order[
                "simulation_schedule"
            ]["PLACED"]
        ):

            result = cancel_order(
                self.user_id,
                order["order_id"]
            )

        self.assertEqual(
            result["status"],
            "CANCELLED"
        )

    def test_cancel_accepted_order(self):

        order = self.place_test_order()

        self.track_at(order, "ACCEPTED")

        with patch(
            "app.order_tracking.time.time",
            return_value=order[
                "simulation_schedule"
            ]["ACCEPTED"]
        ):

            result = cancel_order(
                self.user_id,
                order["order_id"]
            )

        self.assertEqual(
            result["status"],
            "CANCELLED"
        )

    def test_preparing_cancellation_rejected(self):

        order = self.place_test_order()

        with patch(
            "app.order_tracking.time.time",
            return_value=order[
                "simulation_schedule"
            ]["PREPARING"]
        ):

            with self.assertRaises(
                OrderCancellationError
            ):

                cancel_order(
                    self.user_id,
                    order["order_id"]
                )

        with database_transaction() as conn:

            row = conn.execute(
                """
                SELECT status
                FROM orders
                WHERE id = ?
                """,
                (order["order_id"],)
            ).fetchone()

        self.assertEqual(
            row["status"],
            "PREPARING"
        )

    def test_cancelled_order_does_not_advance(self):

        order = self.place_test_order()

        with patch(
            "app.order_tracking.time.time",
            return_value=order[
                "simulation_schedule"
            ]["PLACED"]
        ):

            cancel_order(
                self.user_id,
                order["order_id"]
            )

        result = self.track_at(
            order,
            "DELIVERED"
        )

        self.assertEqual(
            result["status"],
            "CANCELLED"
        )

    def test_concurrent_cancellation(self):

        order = self.place_test_order()

        def attempt_cancel(_):

            return cancel_order(
                self.user_id,
                order["order_id"]
            )["status"]

        with patch(
            "app.order_tracking.time.time",
            return_value=order[
                "simulation_schedule"
            ]["PLACED"]
        ):

            with ThreadPoolExecutor(
                max_workers=5
            ) as executor:

                results = list(
                    executor.map(
                        attempt_cancel,
                        range(5)
                    )
                )

        self.assertEqual(
            results,
            ["CANCELLED"] * 5
        )

        result = track_order(
            self.user_id,
            order["order_id"]
        )

        self.assertEqual(
            len([
                event
                for event in result["status_history"]
                if event["status"] == "CANCELLED"
            ]),
            1
        )

    # ==========================================
    # SECURITY AND ORDER HISTORY
    # ==========================================

    def test_cross_customer_tracking(self):

        order = self.place_test_order()

        with self.assertRaises(
            OrderNotFoundError
        ):

            track_order(
                self.other_user_id,
                order["order_id"]
            )

    def test_cross_customer_cancellation(self):

        order = self.place_test_order()

        with self.assertRaises(
            OrderNotFoundError
        ):

            cancel_order(
                self.other_user_id,
                order["order_id"]
            )

    def test_customer_order_history(self):

        order = self.place_test_order()

        result = get_order_history(
            self.user_id
        )

        self.assertEqual(
            result["total_orders"],
            1
        )

        self.assertEqual(
            result["orders"][0]["order_id"],
            order["order_id"]
        )

        other = get_order_history(
            self.other_user_id
        )

        self.assertEqual(
            other["total_orders"],
            0
        )

    def test_history_pagination(self):

        self.place_test_order()

        result = get_order_history(
            self.user_id,
            limit=1,
            offset=1
        )

        self.assertEqual(
            result["returned_orders"],
            0
        )

        self.assertEqual(
            result["total_orders"],
            1
        )

    def test_invalid_pagination(self):

        with self.assertRaises(
            OrderTrackingValidationError
        ):

            get_order_history(
                self.user_id,
                limit=0
            )

        with self.assertRaises(
            OrderTrackingValidationError
        ):

            get_order_history(
                self.user_id,
                offset=-1
            )

    def test_historical_price_preserved(self):

        order = self.place_test_order()

        with database_transaction(
            write=True
        ) as conn:

            conn.execute(
                """
                UPDATE dishes
                SET price = 999
                WHERE id = 'D1'
                """
            )

        result = track_order(
            self.user_id,
            order["order_id"]
        )

        self.assertEqual(
            result["total_price"],
            100
        )

        self.assertEqual(
            result["items"][0]["unit_price"],
            100
        )

    # ==========================================
    # BACKGROUND SIMULATOR
    # ==========================================

    def test_background_simulator_advances_order(self):

        order = self.place_test_order()

        advance_due_orders(
            now=order[
                "simulation_schedule"
            ]["DELIVERED"]
        )

        with database_transaction() as conn:

            row = conn.execute(
                """
                SELECT status
                FROM orders
                WHERE id = ?
                """,
                (order["order_id"],)
            ).fetchone()

        self.assertEqual(
            row["status"],
            "DELIVERED"
        )

    # ==========================================
    # PROTECTED ORDER APIS
    # ==========================================

    def test_api_authentication_required(self):

        with TestClient(app) as client:

            response = client.get(
                "/orders"
            )

        self.assertEqual(
            response.status_code,
            401
        )

    def test_authenticated_tracking_api(self):

        order = self.place_test_order()

        with TestClient(app) as client:

            response = client.get(
                f"/orders/{order['order_id']}",
                headers=self.make_headers()
            )

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertEqual(
            response.json()["order_id"],
            order["order_id"]
        )

    def test_authenticated_cancel_api(self):

        order = self.place_test_order()

        with patch(
            "app.order_tracking.time.time",
            return_value=order[
                "simulation_schedule"
            ]["PLACED"]
        ):

            with TestClient(app) as client:

                response = client.post(
                    f"/orders/{order['order_id']}/cancel",
                    headers=self.make_headers()
                )

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertEqual(
            response.json()["status"],
            "CANCELLED"
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
