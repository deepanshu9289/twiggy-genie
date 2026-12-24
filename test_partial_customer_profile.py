import json
import sqlite3

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import app.database as database

from app.database import (
    get_connection,
    create_users_table,
    create_customer_profile_tables,
)

from app.profile_validation import (
    PROFILE_EDITABLE_FIELDS,
    get_default_profile_preferences,
)

from app.profile_service import (
    InvalidProfileCustomerError,
    ProfileCustomerNotFoundError,
    InactiveProfileCustomerError,
    ProfileDatabaseError,
    ProfileDataIntegrityError,
    get_customer_profile,
    update_customer_profile,
    update_customer_profile_partial,
    extract_profile_preferences,
    serialize_customer_profile,
)

from test_profile_service_foundation import (
    calculate_database_hash,
    create_test_customer,
    expect_error,
)

from test_profile_initialization import (
    count_profiles,
    execute_sql,
)

from test_update_customer_profile import (
    create_sample_preferences,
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
            f"PASS {passed}: {description}"
        )


    print("\nPARTIAL CUSTOMER PROFILE UPDATE TESTS")

    print("=" * 65)


    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (
            Path(temporary_directory)
            / "partial_profile_test.db"
        )


        try:

            database.DB_PATH = temporary_db_path

            create_users_table()

            create_customer_profile_tables()


            customer_one = str(uuid4())

            customer_two = str(uuid4())

            inactive_customer = str(uuid4())

            unknown_customer = str(uuid4())

            rollback_customer = str(uuid4())

            concurrent_customer = str(uuid4())


            conn = get_connection()


            try:

                for user_id in (

                    customer_one,

                    customer_two,

                    rollback_customer,

                    concurrent_customer,

                ):

                    create_test_customer(
                        conn,
                        user_id
                    )


                create_test_customer(
                    conn,
                    inactive_customer,
                    active=0
                )


                conn.commit()


            finally:

                conn.close()


            # TEST 1

            check(
                count_profiles() == 0,
                "No profiles exist initially"
            )


            # TEST 2

            initialized = update_customer_profile_partial(
                customer_one,
                {"preferred_budget": 500}
            )

            check(
                initialized["user_id"] == customer_one,
                "Missing profile initialized and updated"
            )


            # TEST 3

            check(
                initialized["preferred_budget"] == 500.0,
                "Initial budget persisted"
            )


            # TEST 4

            expected = get_default_profile_preferences()

            expected["preferred_budget"] = 500.0

            check(
                extract_profile_preferences(initialized)
                == expected,
                "Other preferences retain defaults"
            )


            # TEST 5

            check(
                count_profiles(customer_one) == 1,
                "Exactly one profile created"
            )


            # TEST 6

            baseline = update_customer_profile(
                customer_one,
                create_sample_preferences()
            )

            updates = {
                "preferred_budget": 800
            }

            original_updates = deepcopy(updates)

            updated = update_customer_profile_partial(
                customer_one,
                updates
            )

            check(
                updated["preferred_budget"] == 800.0,
                "Single budget update successful"
            )


            # TESTS 7-14

            for field in PROFILE_EDITABLE_FIELDS:

                if field == "preferred_budget":

                    continue

                check(
                    updated[field] == baseline[field],
                    f"Unsubmitted field preserved: {field}"
                )


            # TEST 15

            check(
                updates == original_updates,
                "Original update input unchanged"
            )


            # TEST 16

            check(
                get_customer_profile(customer_one)
                == updated,
                "Partial update persisted in database"
            )


            # TEST 17

            multiple = update_customer_profile_partial(
                customer_one,
                {
                    "preferred_city": "Mumbai",
                    "preferred_budget": 900,
                    "max_spice": 3,
                    "min_rating": 4.8,
                }
            )

            check(
                multiple["preferred_city"] == "Mumbai"
                and multiple["preferred_budget"] == 900.0
                and multiple["max_spice"] == 3
                and multiple["min_rating"] == 4.8,
                "Multiple preferences updated together"
            )


            # TEST 18

            check(
                multiple["allergens"] == ["peanut"],
                "Allergies preserved during multiple updates"
            )


            # TEST 19

            check(
                multiple["disliked_ingredients"]
                == ["mushroom"],
                "Disliked ingredients preserved"
            )


            # TEST 20

            check(
                multiple["created_at"]
                == baseline["created_at"],
                "Creation timestamp preserved"
            )


            # TEST 21

            second_profile = get_customer_profile(
                customer_two
            )

            check(
                extract_profile_preferences(second_profile)
                == get_default_profile_preferences(),
                "Second customer has independent defaults"
            )


            # TEST 22

            execute_sql(
                """
                UPDATE customer_profiles
                SET updated_at = ?
                WHERE user_id = ?
                """,
                (
                    "2000-01-01 00:00:00",
                    customer_one,
                )
            )

            identical = update_customer_profile_partial(
                customer_one,
                {"preferred_budget": 900}
            )

            check(
                identical["updated_at"]
                == "2000-01-01 00:00:00",
                "Identical partial update preserves timestamp"
            )


            # TEST 23

            changed = update_customer_profile_partial(
                customer_one,
                {"preferred_budget": 950}
            )

            check(
                changed["updated_at"]
                != "2000-01-01 00:00:00",
                "Changed preference refreshes timestamp"
            )


            # TEST 24

            check(
                get_customer_profile(customer_two)
                == second_profile,
                "Other customer profile remains unchanged"
            )


            # TEST 25

            normalized = update_customer_profile_partial(
                customer_one,
                {
                    "preferred_city": "New Delhi",
                    "preferred_budget": "Rs. 750",
                    "preferred_platform": "SWIGGY",
                }
            )

            check(
                normalized["preferred_city"] == "Delhi"
                and normalized["preferred_budget"] == 750.0
                and normalized["preferred_platform"] == "swiggy",
                "Preference aliases normalized"
            )


            # TEST 26

            check(
                normalized["allergens"] == ["peanut"],
                "Normalization preserves allergies"
            )


            # TEST 27

            cleared = update_customer_profile_partial(
                customer_one,
                {
                    "preferred_budget": None,
                    "preferred_platform": "",
                }
            )

            check(
                cleared["preferred_budget"] is None
                and cleared["preferred_platform"] == "",
                "Optional preferences explicitly cleared"
            )


            # TEST 28

            check(
                cleared["allergens"] == ["peanut"],
                "Clearing optional fields preserves allergies"
            )


            # TEST 29

            allergy_updated = update_customer_profile_partial(
                customer_one,
                {
                    "allergens": ["dairy", "peanut"]
                }
            )

            check(
                allergy_updated["allergens"]
                == ["dairy", "peanut"],
                "Explicit allergen update persisted"
            )


            # TEST 30

            allergy_cleared = update_customer_profile_partial(
                customer_one,
                {"allergens": []}
            )

            check(
                allergy_cleared["allergens"] == [],
                "Explicit allergy clearing supported"
            )


            # TEST 31

            restored = update_customer_profile_partial(
                customer_one,
                {"allergens": ["peanut"]}
            )

            check(
                restored["allergens"] == ["peanut"],
                "Allergen preference restored"
            )


            # TEST 32

            check(
                expect_error(
                    ValueError,
                    update_customer_profile_partial,
                    customer_one,
                    {"diet": "nonveg"}
                ),
                "Nonvegetarian diet rejected while Jain enabled"
            )


            # TEST 33

            disabled_jain = update_customer_profile_partial(
                customer_one,
                {"jain_only": False}
            )

            check(
                disabled_jain["jain_only"] is False
                and disabled_jain["diet"] == "veg",
                "Disabling Jain preserves vegetarian diet"
            )


            # TEST 34

            nonveg = update_customer_profile_partial(
                customer_one,
                {"diet": "nonveg"}
            )

            check(
                nonveg["diet"] == "nonveg",
                "Compatible diet change accepted"
            )


            # TEST 35

            check(
                expect_error(
                    ValueError,
                    update_customer_profile_partial,
                    customer_one,
                    {"jain_only": True}
                ),
                "Jain mode rejected for nonvegetarian diet"
            )


            # TEST 36

            compatible = update_customer_profile_partial(
                customer_one,
                {
                    "diet": "veg",
                    "jain_only": True,
                }
            )

            check(
                compatible["diet"] == "veg"
                and compatible["jain_only"] is True,
                "Compatible simultaneous changes accepted"
            )


            saved_profile = get_customer_profile(
                customer_one
            )


            # TESTS 37-41

            for invalid_input in (

                None,

                [],

                {},

                "invalid",

                {123: "invalid"},

            ):

                check(
                    expect_error(
                        ValueError,
                        update_customer_profile_partial,
                        customer_one,
                        invalid_input
                    ),
                    f"Invalid update rejected: {invalid_input!r}"
                )


            # TESTS 42-47

            for field in (

                "user_id",

                "created_at",

                "updated_at",

                "password_hash",

                "is_active",

                "unknown_field",

            ):

                check(
                    expect_error(
                        ValueError,
                        update_customer_profile_partial,
                        customer_one,
                        {field: "unauthorized"}
                    ),
                    f"Protected or unknown field rejected: {field}"
                )


            # TESTS 48-56

            invalid_preferences = [

                ("preferred_city", "Hapur"),

                ("diet", "invalid"),

                ("allergens", ["unknown-allergen"]),

                ("disliked_ingredients", 123),

                ("jain_only", 123),

                ("max_spice", 6),

                ("preferred_budget", -100),

                ("min_rating", 6),

                ("preferred_platform", "unknown"),

            ]


            for field, value in invalid_preferences:

                check(
                    expect_error(
                        ValueError,
                        update_customer_profile_partial,
                        customer_one,
                        {field: value}
                    ),
                    f"Invalid preference rejected: {field}"
                )


            # TEST 57

            check(
                expect_error(
                    ValueError,
                    update_customer_profile_partial,
                    customer_one,
                    {
                        "preferred_budget": 1000,
                        "min_rating": 10,
                    }
                ),
                "Mixed valid and invalid update rejected"
            )


            # TEST 58

            check(
                get_customer_profile(customer_one)
                == saved_profile,
                "Invalid updates leave entire profile unchanged"
            )


            # TEST 59

            check(
                expect_error(
                    InvalidProfileCustomerError,
                    update_customer_profile_partial,
                    "invalid-id",
                    {"preferred_budget": 500}
                ),
                "Invalid customer ID rejected"
            )


            # TEST 60

            check(
                expect_error(
                    ProfileCustomerNotFoundError,
                    update_customer_profile_partial,
                    unknown_customer,
                    {"preferred_budget": 500}
                ),
                "Unknown customer rejected"
            )


            # TEST 61

            check(
                count_profiles(unknown_customer) == 0,
                "Unknown customer profile not created"
            )


            # TEST 62

            check(
                expect_error(
                    InactiveProfileCustomerError,
                    update_customer_profile_partial,
                    inactive_customer,
                    {"preferred_budget": 500}
                ),
                "Inactive customer rejected"
            )


            # TEST 63

            check(
                count_profiles(inactive_customer) == 0,
                "Inactive customer profile not created"
            )


            # TEST 64

            execute_sql(
                """
                UPDATE users
                SET is_active = 0
                WHERE id = ?
                """,
                (customer_one,)
            )

            check(
                expect_error(
                    InactiveProfileCustomerError,
                    update_customer_profile_partial,
                    customer_one,
                    {"preferred_budget": 500}
                ),
                "Inactive existing customer rejected"
            )


            # TEST 65

            execute_sql(
                """
                UPDATE users
                SET is_active = 1
                WHERE id = ?
                """,
                (customer_one,)
            )

            check(
                get_customer_profile(customer_one)
                == saved_profile,
                "Reactivated customer preferences preserved"
            )


            # TEST 66

            execute_sql(
                """
                UPDATE customer_profiles
                SET allergens = ?
                WHERE user_id = ?
                """,
                (
                    "invalid-json",
                    customer_one,
                )
            )

            check(
                expect_error(
                    ProfileDataIntegrityError,
                    update_customer_profile_partial,
                    customer_one,
                    {"preferred_budget": 500}
                ),
                "Corrupted existing profile rejected"
            )


            # TEST 67

            conn = get_connection()

            try:

                stored = conn.execute(
                    """
                    SELECT allergens
                    FROM customer_profiles
                    WHERE user_id = ?
                    """,
                    (customer_one,)
                ).fetchone()[0]

            finally:

                conn.close()

            check(
                stored == "invalid-json",
                "Corrupted allergies not silently overwritten"
            )


            # TEST 68

            execute_sql(
                """
                UPDATE customer_profiles
                SET allergens = ?
                WHERE user_id = ?
                """,
                (
                    json.dumps(saved_profile["allergens"]),
                    customer_one,
                )
            )

            check(
                get_customer_profile(customer_one)
                == saved_profile,
                "Explicitly repaired profile retrieved"
            )


            # TEST 69

            with patch(
                "app.transaction_manager.get_connection",
                side_effect=sqlite3.OperationalError(
                    "Simulated connection failure"
                )
            ):

                check(
                    expect_error(
                        ProfileDatabaseError,
                        update_customer_profile_partial,
                        customer_one,
                        {"preferred_budget": 500}
                    ),
                    "Connection failure translated correctly"
                )


            # TEST 70

            check(
                expect_error(
                    ValueError,
                    update_customer_profile_partial,
                    rollback_customer,
                    {"preferred_budget": -500}
                ),
                "Invalid update for missing profile rejected"
            )


            # TEST 71

            check(
                count_profiles(rollback_customer) == 0,
                "Invalid update rolls back profile initialization"
            )


            # TEST 72

            with patch(
                "app.profile_service."
                "write_customer_profile_preferences",
                side_effect=RuntimeError(
                    "Simulated write failure"
                )
            ):

                check(
                    expect_error(
                        RuntimeError,
                        update_customer_profile_partial,
                        rollback_customer,
                        {"preferred_budget": 500}
                    ),
                    "Simulated write failure propagated"
                )


            # TEST 73

            check(
                count_profiles(rollback_customer) == 0,
                "Failed write leaves no partial profile"
            )


            # TEST 74

            call_count = 0

            def fail_after_update(row):

                nonlocal call_count

                call_count += 1

                if call_count == 3:

                    raise RuntimeError(
                        "Simulated post-update failure"
                    )

                return serialize_customer_profile(row)


            with patch(
                "app.profile_service."
                "serialize_customer_profile",
                side_effect=fail_after_update
            ):

                check(
                    expect_error(
                        RuntimeError,
                        update_customer_profile_partial,
                        customer_one,
                        {"preferred_budget": 1200}
                    ),
                    "Post-update failure propagated"
                )


            # TEST 75

            check(
                get_customer_profile(customer_one)
                == saved_profile,
                "Failed update completely rolled back"
            )


            # TEST 76

            recovered = update_customer_profile_partial(
                rollback_customer,
                {"preferred_budget": 600}
            )

            check(
                recovered["preferred_budget"] == 600.0,
                "Update succeeds after rollback"
            )


            # TEST 77

            concurrent_updates = [

                {"preferred_city": "Pune"},

                {"preferred_budget": 850},

                {"min_rating": 4.5},

                {"max_spice": 2},

                {"preferred_platform": "swiggy"},

                {"allergens": ["peanut"]},

                {"disliked_ingredients": ["mushroom"]},

            ]

            barrier = Barrier(
                len(concurrent_updates)
            )


            def perform_update(update):

                barrier.wait(timeout=15)

                return update_customer_profile_partial(
                    concurrent_customer,
                    update
                )


            with ThreadPoolExecutor(
                max_workers=len(concurrent_updates)
            ) as executor:

                results = list(
                    executor.map(
                        perform_update,
                        concurrent_updates
                    )
                )


            check(
                len(results) == len(concurrent_updates),
                "Concurrent partial updates completed"
            )


            # TEST 78

            concurrent_profile = get_customer_profile(
                concurrent_customer
            )

            expected_concurrent = (
                get_default_profile_preferences()
            )

            for update in concurrent_updates:

                expected_concurrent.update(update)

            check(
                extract_profile_preferences(concurrent_profile)
                == expected_concurrent,
                "All independent concurrent changes preserved"
            )


            # TEST 79

            check(
                count_profiles(concurrent_customer) == 1,
                "Concurrent updates create no duplicate profile"
            )


            # TEST 80

            check(
                get_customer_profile(customer_two)
                == second_profile,
                "Other customer remains unchanged"
            )


            # TEST 81

            check(
                count_profiles() == 4,
                "Expected total profile count verified"
            )


            conn = get_connection()


            try:

                # TEST 82

                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM users"
                    ).fetchone()[0] == 5,
                    "Customer account count unchanged"
                )


                # TEST 83

                check(
                    conn.execute(
                        "PRAGMA foreign_keys"
                    ).fetchone()[0] == 1,
                    "Foreign keys enabled"
                )


                # TEST 84

                check(
                    conn.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0] == "ok",
                    "Temporary database integrity verified"
                )


                # TEST 85

                check(
                    len(
                        conn.execute(
                            "PRAGMA foreign_key_check"
                        ).fetchall()
                    ) == 0,
                    "No foreign key violations"
                )


            finally:

                conn.close()


        finally:

            database.DB_PATH = original_db_path


    # TEST 86

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )


    # TEST 87

    check(
        not temporary_db_path.exists(),
        "Temporary database removed"
    )


    # TEST 88

    check(
        calculate_database_hash(original_db_path)
        == original_hash,
        "Original database unchanged"
    )


    assert passed == 88, (
        f"Unexpected test count: {passed}"
    )


    print("\n" + "=" * 65)

    print(
        f"ALL {passed} PARTIAL CUSTOMER "
        f"PROFILE UPDATE TESTS PASSED"
    )

    print("=" * 65)


if __name__ == "__main__":

    run_tests()