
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

from app.personalization_service import (
    resolve_personalized_preferences,
    evaluate_personalized_dish,
    get_personalized_recommendations,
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


def create_context(
    preferences=None,
    default_address=None
):

    profile = get_default_profile_preferences()

    profile.update(preferences or {})

    city = (
        default_address["city"]
        if default_address
        else profile["preferred_city"]
    )

    return {

        "profile": profile,

        "has_default_address": (
            default_address is not None
        ),

        "default_address": default_address,

        "effective_city": city,

        "delivery_city_supported": city in {
            "Delhi",
            "Mumbai",
            "Pune",
            "Chennai",
            "Bengaluru",
            "Hyderabad",
        },

    }


def create_test_dish(**updates):

    dish = {

        "dish_id": "TEST_DISH",

        "dish_name": "Paneer Tikka",

        "restaurant_id": "TEST_RESTAURANT",

        "restaurant": "Test Restaurant",

        "city": "Delhi",

        "price": 200.0,

        "rating": 4.5,

        "restaurant_rating": 4.4,

        "diet": "veg",

        "allergens": ["dairy"],

        "jain_friendly": True,

        "spice_level": 2,

        "prep_minutes": 20,

    }

    dish.update(updates)

    return dish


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

    print("\nPERSONALIZED RECOMMENDATION TESTS")

    print("=" * 70)

    saved = {

        "preferred_city": "Delhi",

        "preferred_budget": 500.0,

        "diet": "veg",

        "allergens": ["peanut"],

        "disliked_ingredients": ["mushroom"],

        "jain_only": True,

        "max_spice": 2,

        "min_rating": 4.0,

        "preferred_platform": "zomato",

    }

    context = create_context(saved)

    preferences = resolve_personalized_preferences(
        context,
        {}
    )

    check(
        preferences["city"] == "Delhi",
        "Saved city applied"
    )

    check(
        preferences["budget"] == 500.0,
        "Saved budget applied"
    )

    check(
        preferences["preferred_platform"] == "zomato",
        "Saved platform preference applied"
    )

    # Restriction merging.

    merged = resolve_personalized_preferences(
        context,
        {
            "budget": 800,
            "allergens": ["soy"],
            "jain_only": False,
            "max_spice": 5,
            "min_rating": 2,
        }
    )

    check(
        merged["budget"] == 500.0,
        "Saved budget ceiling preserved"
    )

    check(
        set(merged["allergens"]) == {
            "peanut",
            "soy"
        },
        "Saved and requested allergies combined"
    )

    check(
        merged["jain_only"] is True,
        "Saved Jain restriction preserved"
    )

    check(
        merged["max_spice"] == 2,
        "Maximum spice restriction preserved"
    )

    check(
        merged["min_rating"] == 4.0,
        "Saved minimum rating preserved"
    )

    stricter = resolve_personalized_preferences(
        context,
        {
            "budget": 300,
            "max_spice": 1,
            "min_rating": 4.5,
        }
    )

    check(
        stricter["budget"] == 300.0
        and stricter["max_spice"] == 1
        and stricter["min_rating"] == 4.5,
        "Stricter request preferences accepted"
    )

    check(
        expect_error(
            ValueError,
            resolve_personalized_preferences,
            context,
            {
                "diet": "nonveg"
            }
        ),
        "Conflicting dietary preference rejected"
    )

    address_context = create_context(
        saved,
        {
            "city": "Mumbai"
        }
    )

    check(
        resolve_personalized_preferences(
            address_context,
            {}
        )["city"] == "Mumbai",
        "Default address overrides preferred city"
    )

    check(
        expect_error(
            ValueError,
            resolve_personalized_preferences,
            address_context,
            {
                "city": "Delhi"
            }
        ),
        "Conflicting delivery city rejected"
    )

    # Dish safety tests.

    candidate, reason = evaluate_personalized_dish(
        create_test_dish(),
        preferences
    )

    check(
        candidate is not None and reason is None,
        "Compatible dish accepted"
    )

    unsafe_dishes = [

        (
            {"allergens": ["peanut"]},
            "allergen_conflict_or_unverified"
        ),

        (
            {"allergens": []},
            "allergen_conflict_or_unverified"
        ),

        (
            {"allergens": None},
            "allergen_conflict_or_unverified"
        ),

        (
            {"jain_friendly": False},
            "jain_incompatible"
        ),

        (
            {"spice_level": 5},
            "spice_incompatible"
        ),

        (
            {"price": 900},
            "over_budget"
        ),

        (
            {"rating": 3.0},
            "below_minimum_rating"
        ),

        (
            {"diet": "nonveg"},
            "diet_mismatch"
        ),

        (
            {
                "dish_name": "Mushroom Tikka"
            },
            "disliked_ingredient_name_match"
        ),

        (
            {
                "dish_name": "Roasted Mushrooms"
            },
            "disliked_ingredient_name_match"
        ),

        (
            {"city": "Mumbai"},
            "city_mismatch"
        ),

        (
            {"price": float("nan")},
            "invalid_dish_data"
        ),

    ]

    for updates, expected_reason in unsafe_dishes:

        candidate, reason = evaluate_personalized_dish(
            create_test_dish(**updates),
            preferences
        )

        check(
            candidate is None
            and reason == expected_reason,
            f"Incompatible dish rejected: {expected_reason}"
        )

    # Controlled service test.

    user_id = str(uuid4())

    with patch(
        "app.personalization_service.get_customer_profile_with_address",
        return_value=context
    ):

        with patch(
            "app.personalization_service.search_food",
            return_value=[
                create_test_dish(
                    dish_id="SAFE_DISH"
                ),
                create_test_dish(
                    dish_id="UNSAFE_DISH",
                    allergens=["peanut"]
                ),
            ]
        ):

            result = get_personalized_recommendations(
                user_id,
                {}
            )

            check(
                result["total_candidates"] == 2
                and result["total_eligible"] == 1,
                "Safety filtering occurs before ranking"
            )

            check(
                result["recommendations"][0][
                    "dish_id"
                ] == "SAFE_DISH",
                "Incompatible dish cannot reach recommendations"
            )

            check(
                "recommendation_score"
                in result["recommendations"][0],
                "Existing recommendation scoring retained"
            )

            check(
                result["external_platform_data_available"]
                is False
                and result["order_placed"] is False,
                "No fabricated platform connection or order"
            )

    # Missing city or budget requires customer input.

    with patch(
        "app.personalization_service.get_customer_profile_with_address",
        return_value=create_context()
    ):

        with patch(
            "app.personalization_service.search_food"
        ) as mock_search:

            result = get_personalized_recommendations(
                user_id,
                {}
            )

            check(
                result["status"] == "needs_input"
                and set(result["required_fields"])
                == {"city", "budget"},
                "Missing preferences explicitly requested"
            )

            check(
                not mock_search.called,
                "Incomplete request does not perform search"
            )

    # Unsupported delivery city.

    with patch(
        "app.personalization_service.get_customer_profile_with_address",
        return_value=create_context(
            saved,
            {
                "city": "Hapur"
            }
        )
    ):

        with patch(
            "app.personalization_service.search_food"
        ) as mock_search:

            result = get_personalized_recommendations(
                user_id,
                {}
            )

            check(
                result["status"]
                == "unsupported_delivery_city"
                and not mock_search.called,
                "Unsupported default city handled without fallback"
            )

    # ==========================================
    # ACTUAL DATASET AND PROTECTED API TESTS
    # ==========================================

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )

    with TemporaryDirectory() as temporary_directory:

        test_database = (
            Path(temporary_directory)
            / "personalization_test.db"
        )

        create_database_snapshot(
            Path(original_db_path).resolve(),
            test_database
        )

        try:

            database.DB_PATH = test_database

            customer_id = str(uuid4())

            conn = get_connection()

            try:

                create_test_customer(
                    conn,
                    customer_id
                )

                conn.commit()

            finally:

                conn.close()

            actual_preferences = (
                get_default_profile_preferences()
            )

            actual_preferences[
                "preferred_city"
            ] = "Delhi"

            actual_preferences[
                "preferred_budget"
            ] = 1000000.0

            update_customer_profile(
                customer_id,
                actual_preferences
            )

            token = create_access_token(
                user_id=customer_id
            )

            headers = {
                "Authorization": f"Bearer {token}"
            }

            with TestClient(app) as client:

                unauthorized = client.post(
                    "/profile/recommendations",
                    json={}
                )

                check(
                    unauthorized.status_code == 401,
                    "Personalized API requires JWT"
                )

                forged_identity = client.post(
                    "/profile/recommendations",
                    headers=headers,
                    json={
                        "user_id": str(uuid4())
                    }
                )

                check(
                    forged_identity.status_code == 422,
                    "Forged customer identity rejected"
                )

                response = client.post(
                    "/profile/recommendations",
                    headers=headers,
                    json={
                        "limit": 5
                    }
                )

                check(
                    response.status_code == 200,
                    "Actual dataset recommendation request succeeds"
                )

                data = response.json()

                check(
                    data["total_candidates"] > 0,
                    "Actual dataset contains matching dishes"
                )

                check(
                    0 < len(data["recommendations"]) <= 5,
                    "Actual dataset recommendations returned"
                )

                check(
                    all(
                        item["city"] == "Delhi"
                        for item in data["recommendations"]
                    ),
                    "Actual recommendations respect saved city"
                )

                check(
                    data["preferences"]["budget"]
                    == 1000000.0,
                    "Actual recommendations use saved budget"
                )

                check(
                    response.headers.get(
                        "Cache-Control"
                    ) == "no-store",
                    "Personalized response caching disabled"
                )

            check(
                verify_database_integrity(test_database),
                "Personalization database integrity verified"
            )

        finally:

            database.DB_PATH = original_db_path

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )

    check(
        not test_database.exists(),
        "Temporary database removed"
    )

    check(
        calculate_database_hash(original_db_path)
        == original_hash,
        "Original database unchanged"
    )

    print("=" * 70)

    print(
        f"ALL {passed} PERSONALIZED RECOMMENDATION TESTS PASSED"
    )

    print("=" * 70)


if __name__ == "__main__":

    run_tests()
