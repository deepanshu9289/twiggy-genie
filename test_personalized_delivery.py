
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

import app.database as database

from app.api import app

from app.database import get_connection

from app.security import create_access_token

from app.profile_validation import (
    get_default_profile_preferences,
)

from app.profile_service import (
    update_customer_profile,
)

from app.address_service import (
    add_address,
    set_default_address,
)

from app.personalized_delivery import (
    normalize_delivery_dish_id,
    resolve_default_delivery_location,
    estimate_delivery_for_context,
    enrich_personalized_recommendations,
)

from run_profile_regression import (
    create_database_snapshot,
    verify_database_integrity,
)

from test_profile_service_foundation import (
    calculate_database_hash,
    create_test_customer,
    expect_error,
)

from test_complete_address import (
    create_sample_address,
)


def create_test_context(

    city="Delhi",

    latitude=28.6139,

    longitude=77.2090,

    supported=True,

    has_address=True

):

    return {

        "has_default_address": has_address,

        "delivery_city_supported": supported,

        "default_address": {

            "city": city,

            "latitude": latitude,

            "longitude": longitude,

        } if has_address else None,

    }


def create_test_estimate(
    city="Delhi"
):

    return {

        "dish_id": "TEST_DISH",

        "dish_name": "Test Dish",

        "restaurant_id": "TEST_RESTAURANT",

        "restaurant": "Test Restaurant",

        "city": city,

        "distance_km": 3.0,

        "estimated_road_km": 3.9,

        "prep_minutes": 20,

        "travel_minutes": 12,

        "eta_minutes": 32,

        "estimate_type": "approximate",

        "live_traffic": False,

    }


def run_tests():

    if not __debug__:

        raise RuntimeError(
            "Assertions must be enabled."
        )

    passed = 0

    def check(condition, description):

        nonlocal passed

        assert condition, description

        passed += 1

        print(
            f"PASS {passed}: {description}",
            flush=True
        )

    print("\nPERSONALIZED DELIVERY ETA TESTS")

    print("=" * 70)

    # ==========================================
    # DISH IDENTIFIER TESTS
    # ==========================================

    check(
        normalize_delivery_dish_id(
            "  test_dish  "
        ) == "TEST_DISH",
        "Dish identifier normalization"
    )

    for invalid in (
        None,
        True,
        123,
        "",
        "  ",
        "A" * 101,
        "dish\nid",
    ):

        check(
            expect_error(
                ValueError,
                normalize_delivery_dish_id,
                invalid
            ),
            "Invalid dish identifier rejected"
        )

    # ==========================================
    # SAVED LOCATION VALIDATION
    # ==========================================

    valid_context = create_test_context()

    check(
        resolve_default_delivery_location(
            valid_context
        )["available"] is True,
        "Default address location verified"
    )

    invalid_contexts = [

        (
            create_test_context(
                has_address=False
            ),
            "address_required"
        ),

        (
            create_test_context(
                city="Hapur",
                supported=False
            ),
            "unsupported_delivery_city"
        ),

        (
            create_test_context(
                latitude=None
            ),
            "coordinates_required"
        ),

        (
            create_test_context(
                latitude=100
            ),
            "invalid_coordinates"
        ),

        (
            create_test_context(
                longitude=float("nan")
            ),
            "invalid_coordinates"
        ),

    ]

    for context, expected_status in invalid_contexts:

        with patch(
            "app.personalized_delivery.estimate_delivery"
        ) as mock_estimate:

            result = estimate_delivery_for_context(
                context,
                "TEST_DISH"
            )

            check(
                result["status"] == expected_status
                and result["delivery_estimate"] is None
                and not mock_estimate.called,
                f"Unavailable location handled: {expected_status}"
            )

    # ==========================================
    # CONTROLLED ETA SERVICE TESTS
    # ==========================================

    with patch(
        "app.personalized_delivery.estimate_delivery",
        return_value=create_test_estimate()
    ) as mock_estimate:

        result = estimate_delivery_for_context(
            valid_context,
            "TEST_DISH"
        )

        check(
            result["status"] == "available",
            "Valid delivery estimate returned"
        )

        check(
            mock_estimate.call_args.args
            == ("TEST_DISH", 28.6139, 77.2090),
            "Only saved address coordinates used"
        )

        check(
            result["delivery_estimate"][
                "eta_minutes"
            ] == 32,
            "Preparation and travel time preserved"
        )

        check(
            result["delivery_estimate"][
                "live_traffic"
            ] is False,
            "Approximate ETA correctly identified"
        )

        check(
            result["order_placed"] is False,
            "ETA does not authorize orders"
        )

    with patch(
        "app.personalized_delivery.estimate_delivery",
        return_value=create_test_estimate(
            city="Mumbai"
        )
    ):

        result = estimate_delivery_for_context(
            valid_context,
            "TEST_DISH"
        )

        check(
            result["status"]
            == "cross_city_delivery_not_supported"
            and result["delivery_estimate"] is None,
            "Cross-city delivery blocked"
        )

    for error, expected_status in (

        (
            "Dish not found",
            "dish_not_found"
        ),

        (
            "Restaurant is closed",
            "restaurant_closed"
        ),

    ):

        with patch(
            "app.personalized_delivery.estimate_delivery",
            return_value={
                "error": error
            }
        ):

            result = estimate_delivery_for_context(
                valid_context,
                "TEST_DISH"
            )

            check(
                result["status"] == expected_status
                and result["delivery_estimate"] is None,
                f"Existing service error handled: {error}"
            )

    # ==========================================
    # RECOMMENDATION ENRICHMENT
    # ==========================================

    recommendations = {

        "status": "success",

        "recommendations": [

            {

                "dish_id": "TEST_DISH",

                "recommendation_score": 85.0,

            },

        ],

    }

    with patch(
        "app.personalized_delivery.estimate_delivery",
        return_value=create_test_estimate()
    ):

        enriched = enrich_personalized_recommendations(

            valid_context,

            recommendations

        )

        check(
            enriched["delivery_estimates_available"] == 1,
            "Personalized recommendation enriched with ETA"
        )

        check(
            enriched["recommendations"][0][
                "recommendation_score"
            ] == 85.0,
            "Existing recommendation score preserved"
        )

        check(
            "delivery_estimate"
            not in recommendations["recommendations"][0],
            "Original recommendation data not mutated"
        )

    without_address = enrich_personalized_recommendations(

        create_test_context(
            has_address=False
        ),

        recommendations

    )

    check(
        without_address["total_recommendations"] == 1
        and without_address["recommendations"][0][
            "delivery_estimate"
        ] is None,
        "Recommendations remain available without saved address"
    )

    with patch(
        "app.personalized_delivery.estimate_delivery",
        return_value={
            "error": "Restaurant is closed"
        }
    ):

        enriched = enrich_personalized_recommendations(
            valid_context,
            recommendations
        )

        check(
            enriched["total_recommendations"] == 0
            and enriched["status"] == "no_matches",
            "Newly closed restaurant removed from recommendations"
        )

    # ==========================================
    # ACTUAL DATASET AND API INTEGRATION
    # ==========================================

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )

    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (

            Path(temporary_directory)

            / "personalized_delivery_test.db"

        )

        create_database_snapshot(

            Path(original_db_path).resolve(),

            temporary_db_path

        )

        try:

            database.DB_PATH = temporary_db_path

            customer_id = str(uuid4())

            conn = get_connection()

            try:

                create_test_customer(
                    conn,
                    customer_id
                )

                dish = conn.execute(
                    """
                    SELECT
                        d.id AS dish_id,
                        r.lat,
                        r.lng
                    FROM dishes d
                    JOIN restaurants r
                        ON d.restaurant_id = r.id
                    WHERE r.city = ?
                    AND r.is_open = 1
                    ORDER BY d.id
                    LIMIT 1
                    """,
                    ("Delhi",)
                ).fetchone()

                conn.commit()

            finally:

                conn.close()

            check(
                dish is not None,
                "Actual open restaurant dish located"
            )

            token = create_access_token(
                user_id=customer_id
            )

            headers = {
                "Authorization": f"Bearer {token}"
            }

            with TestClient(app) as client:

                unauthorized = client.post(
                    "/profile/delivery/estimate",
                    json={
                        "dish_id": dish["dish_id"]
                    }
                )

                check(
                    unauthorized.status_code == 401,
                    "Personalized ETA requires authentication"
                )

                no_address = client.post(
                    "/profile/delivery/estimate",
                    headers=headers,
                    json={
                        "dish_id": dish["dish_id"]
                    }
                )

                check(
                    no_address.status_code == 409,
                    "ETA requires a saved default address"
                )

                invalid_request = client.post(
                    "/profile/delivery/estimate",
                    headers=headers,
                    json={
                        "dish_id": dish["dish_id"],
                        "customer_lat": 20.0,
                        "customer_lng": 70.0,
                    }
                )

                check(
                    invalid_request.status_code == 422,
                    "Client coordinate overrides rejected"
                )

                address_input = create_sample_address()

                address_input.update({

                    "label": "Home",

                    "city": "Delhi",

                    "state": "Delhi",

                    "postal_code": "110001",

                    "latitude": dish["lat"],

                    "longitude": dish["lng"],

                })

                address = add_address(
                    customer_id,
                    address_input
                )

                set_default_address(

                    customer_id,

                    address["id"]

                )

                delivery_response = client.post(
                    "/profile/delivery/estimate",
                    headers=headers,
                    json={
                        "dish_id": dish["dish_id"]
                    }
                )

                check(
                    delivery_response.status_code == 200,
                    (
                        "Actual dataset ETA succeeds: "
                        f"{delivery_response.text}"
                    )
                )

                estimate = delivery_response.json()[
                    "delivery_estimate"
                ]

                check(
                    estimate["eta_minutes"]
                    == estimate["prep_minutes"]
                    + estimate["travel_minutes"],
                    "Actual ETA formula verified"
                )

                check(
                    estimate["live_traffic"] is False
                    and estimate["estimate_type"]
                    == "approximate",
                    "Actual estimates are not represented as live"
                )

                missing_dish = client.post(
                    "/profile/delivery/estimate",
                    headers=headers,
                    json={
                        "dish_id": uuid4().hex
                    }
                )

                check(
                    missing_dish.status_code == 404,
                    "Unknown dish API response verified"
                )

                # Actual recommendations with ETA.

                preferences = (
                    get_default_profile_preferences()
                )

                preferences["preferred_city"] = "Delhi"

                preferences["preferred_budget"] = (
                    1000000.0
                )

                update_customer_profile(

                    customer_id,

                    preferences

                )

                recommendation_response = client.post(
                    "/profile/recommendations",
                    headers=headers,
                    json={
                        "limit": 5
                    }
                )

                check(
                    recommendation_response.status_code == 200,
                    (
                        "Actual personalized recommendation "
                        "API succeeds"
                    )
                )

                result = recommendation_response.json()

                check(
                    len(result["recommendations"]) > 0,
                    "Actual recommendations returned"
                )

                check(
                    all(

                        item["delivery_eta_status"]
                        == "available"

                        and item["delivery_estimate"][
                            "city"
                        ] == "Delhi"

                        for item in result[
                            "recommendations"
                        ]

                    ),
                    "Actual recommendations include valid city ETA"
                )

            check(
                verify_database_integrity(
                    temporary_db_path
                ),
                "Delivery test database integrity verified"
            )

        finally:

            database.DB_PATH = original_db_path

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )

    check(
        not temporary_db_path.exists(),
        "Temporary database removed"
    )

    check(
        calculate_database_hash(
            original_db_path
        ) == original_hash,
        "Original database unchanged"
    )

    print("=" * 70)

    print(
        f"ALL {passed} PERSONALIZED DELIVERY ETA TESTS PASSED"
    )

    print("=" * 70)


if __name__ == "__main__":

    run_tests()
