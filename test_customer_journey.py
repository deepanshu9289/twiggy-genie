from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient

from regression_verified_registration import register_verified_test_customer

import app.database as database

from app.api import app

from app.database import get_connection

from app.profile_validation import (
    get_default_profile_preferences,
)

from run_profile_regression import (
    create_database_snapshot,
    verify_database_integrity,
)

from test_profile_service_foundation import (
    calculate_database_hash,
)

from test_complete_address import (
    create_sample_address,
)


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

    def check_status(
        response,
        expected_status,
        description
    ):

        check(
            response.status_code == expected_status,
            (
                f"{description} | "
                f"Expected {expected_status}, "
                f"received {response.status_code}: "
                f"{response.text}"
            )
        )

    print("\nTWIGGY GENIE CUSTOMER JOURNEY TESTS")

    print("=" * 70)

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )

    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (

            Path(temporary_directory)

            / "customer_journey_test.db"

        )

        create_database_snapshot(

            Path(original_db_path).resolve(),

            temporary_db_path

        )

        try:

            database.DB_PATH = temporary_db_path

            # ==================================
            # ACTUAL DATASET FIXTURE
            # ==================================

            conn = get_connection()

            try:

                dish = conn.execute(
                    """
                    SELECT
                        d.id AS dish_id,
                        d.name AS dish_name,
                        d.price,
                        d.veg_type,
                        r.city,
                        r.lat,
                        r.lng
                    FROM dishes d
                    JOIN restaurants r
                        ON d.restaurant_id = r.id
                    WHERE r.is_open = 1
                    AND r.city = 'Delhi'
                    AND d.veg_type = 'veg'
                    AND d.price > 0
                    AND d.price <= 999900
                    ORDER BY d.id
                    LIMIT 1
                    """
                ).fetchone()

            finally:

                conn.close()

            check(
                dish is not None,
                "Actual vegetarian dish located"
            )

            budget = round(
                dish["price"] + 100,
                2
            )

            with TestClient(app) as client:

                # ==================================
                # CUSTOMER REGISTRATION
                # ==================================

                password = "Twiggy-Journey-Test-2026!"

                email_one = (
                    f"journey-{uuid4().hex}@example.com"
                )

                email_two = (
                    f"journey-other-{uuid4().hex}@example.com"
                )

                registration = register_verified_test_customer(
                    client,
                    expected_database=temporary_db_path,
                    json={

                        "full_name": "Journey Customer",

                        "email": email_one,

                        "password": password,

                    }
                )

                check_status(
                    registration,
                    201,
                    "Customer registration successful"
                )

                customer = registration.json()["user"]

                user_id = customer["id"]

                check(
                    "password" not in customer
                    and "password_hash" not in customer,
                    "Sensitive account information excluded"
                )

                second_registration = register_verified_test_customer(
                    client,
                    expected_database=temporary_db_path,
                    json={

                        "full_name": "Second Journey Customer",

                        "email": email_two,

                        "password": password,

                    }
                )

                check_status(
                    second_registration,
                    201,
                    "Second customer registered"
                )

                # ==================================
                # REAL CUSTOMER LOGIN
                # ==================================

                login = client.post(
                    "/auth/login",
                    data={

                        "username": email_one,

                        "password": password,

                    }
                )

                check_status(
                    login,
                    200,
                    "Customer JWT authentication successful"
                )

                token = login.json()["access_token"]

                headers = {

                    "Authorization": f"Bearer {token}"

                }

                second_login = client.post(
                    "/auth/login",
                    data={

                        "username": email_two,

                        "password": password,

                    }
                )

                check_status(
                    second_login,
                    200,
                    "Second customer authentication successful"
                )

                second_token = second_login.json()[
                    "access_token"
                ]

                headers_two = {

                    "Authorization": f"Bearer {second_token}"

                }

                # ==================================
                # CUSTOMER PROFILE INITIALIZATION
                # ==================================

                profile_response = client.get(
                    "/profile",
                    headers=headers
                )

                check_status(
                    profile_response,
                    200,
                    "Customer profile initialized"
                )

                check(
                    profile_response.json()[
                        "user_id"
                    ] == user_id,
                    "Authenticated customer identity preserved"
                )

                # ==================================
                # SAVE PERSONALIZATION PREFERENCES
                # ==================================

                preferences = (
                    get_default_profile_preferences()
                )

                preferences.update({

                    "preferred_city": "Mumbai",

                    "diet": "veg",

                    "preferred_budget": budget,

                    "preferred_platform": "zomato",

                })

                update_response = client.put(

                    "/profile",

                    headers=headers,

                    json=preferences

                )

                check_status(
                    update_response,
                    200,
                    "Customer preferences saved"
                )

                check(
                    update_response.json()[
                        "preferred_platform"
                    ] == "zomato",
                    "Ordering platform preference persisted"
                )

                # ==================================
                # CREATE SAVED DELIVERY ADDRESS
                # ==================================

                address_input = create_sample_address()

                address_input.update({

                    "label": "Home",

                    "city": "Delhi",

                    "state": "Delhi",

                    "postal_code": "110001",

                    "latitude": dish["lat"],

                    "longitude": dish["lng"],

                })

                address_response = client.post(

                    "/profile/addresses",

                    headers=headers,

                    json=address_input

                )

                check_status(
                    address_response,
                    201,
                    "Delivery address created"
                )

                address_id = address_response.json()["id"]

                default_response = client.patch(

                    f"/profile/addresses/{address_id}/default",

                    headers=headers

                )

                check_status(
                    default_response,
                    200,
                    "Default delivery address established"
                )

                context_response = client.get(

                    "/profile/context",

                    headers=headers

                )

                check_status(
                    context_response,
                    200,
                    "Complete customer context retrieved"
                )

                context = context_response.json()

                check(
                    context["effective_city"] == "Delhi"
                    and context["city_source"]
                    == "default_address",
                    "Default address overrides saved preferred city"
                )

                check(
                    context["eta_available"] is True,
                    "Saved coordinates enable delivery ETA"
                )

                # ==================================
                # PERSONALIZED RECOMMENDATIONS
                # ==================================

                recommendation_response = client.post(

                    "/profile/recommendations",

                    headers=headers,

                    json={

                        "limit": 5,

                    }

                )

                check_status(
                    recommendation_response,
                    200,
                    "Personalized recommendations retrieved"
                )

                result = recommendation_response.json()

                recommendations = result["recommendations"]

                check(
                    result["status"] == "success"
                    and len(recommendations) > 0,
                    "Actual dataset produces personalized results"
                )

                check(
                    all(

                        item["city"] == "Delhi"

                        for item in recommendations

                    ),
                    "Recommendations respect delivery city"
                )

                check(
                    all(

                        item["diet"] == "veg"

                        for item in recommendations

                    ),
                    "Recommendations respect saved vegetarian diet"
                )

                check(
                    all(

                        item["price"] <= budget

                        for item in recommendations

                    ),
                    "Recommendations respect saved dish budget"
                )

                check(
                    all(

                        "recommendation_score" in item

                        for item in recommendations

                    ),
                    "Existing ranking engine remains active"
                )

                check(
                    result["preferred_platform"] == "zomato"
                    and result[
                        "external_platform_data_available"
                    ] is False,
                    "Platform preference does not fabricate live data"
                )

                check(
                    result["order_placed"] is False,
                    "Recommendations do not place orders"
                )

                check(
                    all(

                        item["delivery_eta_status"]
                        == "available"

                        and item["delivery_estimate"] is not None

                        for item in recommendations

                    ),
                    "Personalized recommendations include ETA"
                )

                # ==================================
                # SELECT DISH AND VERIFY ETA
                # ==================================

                selected_dish = recommendations[0]

                delivery_response = client.post(

                    "/profile/delivery/estimate",

                    headers=headers,

                    json={

                        "dish_id": selected_dish["dish_id"],

                    }

                )

                check_status(
                    delivery_response,
                    200,
                    "Selected dish delivery estimate retrieved"
                )

                delivery = delivery_response.json()

                estimate = delivery["delivery_estimate"]

                check(
                    estimate["dish_id"] == selected_dish["dish_id"],
                    "Selected dish identity preserved"
                )

                check(
                    estimate["eta_minutes"]
                    == estimate["prep_minutes"]
                    + estimate["travel_minutes"],
                    "End-to-end ETA calculation verified"
                )

                check(
                    estimate["eta_minutes"]
                    == selected_dish[
                        "delivery_estimate"
                    ]["eta_minutes"],
                    "Recommendation and direct ETA are consistent"
                )

                check(
                    estimate["estimate_type"] == "approximate"
                    and estimate["live_traffic"] is False,
                    "ETA accurately labelled as approximate"
                )

                check(
                    delivery["order_placed"] is False,
                    "Delivery estimation does not place orders"
                )

                # ==================================
                # CROSS-CUSTOMER SECURITY
                # ==================================

                cross_customer_address = client.get(

                    f"/profile/addresses/{address_id}",

                    headers=headers_two

                )

                check_status(
                    cross_customer_address,
                    404,
                    "Other customer cannot access delivery address"
                )

                forged_request = client.post(

                    "/profile/recommendations",

                    headers=headers_two,

                    json={

                        "user_id": user_id,

                    }

                )

                check_status(
                    forged_request,
                    422,
                    "Forged recommendation identity rejected"
                )

                second_addresses = client.get(

                    "/profile/addresses",

                    headers=headers_two

                )

                check(
                    second_addresses.status_code == 200
                    and second_addresses.json()[
                        "total_addresses"
                    ] == 0,
                    "Second customer address isolation preserved"
                )

                # ==================================
                # PROFILE RESET
                # ==================================

                reset_response = client.post(

                    "/profile/reset",

                    headers=headers,

                    json={

                        "confirm": True,

                    }

                )

                check_status(
                    reset_response,
                    200,
                    "Customer preferences successfully reset"
                )

                check(
                    reset_response.json()[
                        "preferred_budget"
                    ] is None,
                    "Saved budget cleared after reset"
                )

                reset_context = client.get(

                    "/profile/context",

                    headers=headers

                )

                check(
                    reset_context.status_code == 200
                    and reset_context.json()[
                        "default_address"
                    ]["id"] == address_id,
                    "Profile reset preserves delivery address"
                )

                missing_budget = client.post(

                    "/profile/recommendations",

                    headers=headers,

                    json={}

                )

                check(
                    missing_budget.status_code == 200
                    and missing_budget.json()[
                        "status"
                    ] == "needs_input"
                    and "budget" in missing_budget.json()[
                        "required_fields"
                    ],
                    "Missing budget requires explicit customer input"
                )

                # ==================================
                # ADDRESS REMOVAL
                # ==================================

                deletion = client.delete(

                    f"/profile/addresses/{address_id}",

                    headers=headers

                )

                check_status(
                    deletion,
                    200,
                    "Default delivery address deleted"
                )

                unavailable_delivery = client.post(

                    "/profile/delivery/estimate",

                    headers=headers,

                    json={

                        "dish_id": selected_dish["dish_id"],

                    }

                )

                check_status(
                    unavailable_delivery,
                    409,
                    "ETA unavailable without a default address"
                )

                final_context = client.get(

                    "/profile/context",

                    headers=headers

                )

                check(
                    final_context.status_code == 200
                    and final_context.json()[
                        "default_address"
                    ] is None
                    and final_context.json()[
                        "eta_available"
                    ] is False,
                    "Customer context correctly reflects address removal"
                )

            # ==================================
            # FINAL DATABASE VERIFICATION
            # ==================================

            check(
                verify_database_integrity(
                    temporary_db_path
                ),
                "End-to-end database integrity verified"
            )

        finally:

            database.DB_PATH = original_db_path

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )

    check(
        not temporary_db_path.exists(),
        "Temporary customer journey database removed"
    )

    check(
        calculate_database_hash(original_db_path)
        == original_hash,
        "Original database remains unchanged"
    )

    print("=" * 70)

    print(
        f"ALL {passed} CUSTOMER JOURNEY TESTS PASSED"
    )

    print("=" * 70)


if __name__ == "__main__":

    run_tests()
