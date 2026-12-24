import json
import sqlite3

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import app.database as database

from app.database import (
    get_connection,
    create_users_table,
    create_customer_profile_tables,
)

from app.profile_validation import (
    get_default_profile_preferences,
    validate_complete_profile,
)

from app.profile_service import (
    InvalidProfileCustomerError,
    ProfileCustomerNotFoundError,
    InactiveProfileCustomerError,
    ProfileDatabaseError,
    ProfileDataIntegrityError,
    get_customer_profile,
    update_customer_profile,
    write_customer_profile_preferences,
    extract_profile_preferences,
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


def create_sample_preferences():

    return {

        "preferred_city": "Delhi",

        "diet": "veg",

        "allergens": ["peanut"],

        "disliked_ingredients": ["mushroom"],

        "jain_only": True,

        "max_spice": 2,

        "preferred_budget": 500.0,

        "min_rating": 4.5,

        "preferred_platform": "swiggy",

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
            f"PASS {passed}: {description}"
        )

    print("\nCOMPLETE CUSTOMER PROFILE UPDATE TESTS")

    print("=" * 65)

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )

    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (
            Path(temporary_directory)
            / "profile_update_test.db"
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

            conn = get_connection()

            try:

                for user_id in (

                    customer_one,

                    customer_two,

                    rollback_customer,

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

            preferences = create_sample_preferences()

            updated = update_customer_profile(
                customer_one,
                preferences
            )

            # TEST 2

            check(
                updated["user_id"] == customer_one,
                "Missing profile initialized and updated"
            )

            # TEST 3

            check(
                count_profiles(customer_one) == 1,
                "Exactly one profile created"
            )

            # TEST 4

            check(
                len(updated) == 12,
                "Updated profile contains twelve fields"
            )

            # TEST 5

            check(
                updated["preferred_city"] == "Delhi",
                "Preferred city updated"
            )

            # TEST 6

            check(
                updated["diet"] == "veg",
                "Diet updated"
            )

            # TEST 7

            check(
                updated["allergens"] == ["peanut"],
                "Allergens updated"
            )

            # TEST 8

            check(
                updated["disliked_ingredients"]
                == ["mushroom"],
                "Disliked ingredients updated"
            )

            # TEST 9

            check(
                updated["jain_only"] is True,
                "Jain preference updated"
            )

            # TEST 10

            check(
                updated["max_spice"] == 2,
                "Spice preference updated"
            )

            # TEST 11

            check(
                updated["preferred_budget"] == 500.0,
                "Budget updated"
            )

            # TEST 12

            check(
                updated["min_rating"] == 4.5,
                "Minimum rating updated"
            )

            # TEST 13

            check(
                updated["preferred_platform"] == "swiggy",
                "Preferred platform updated"
            )

            # TEST 14

            check(
                extract_profile_preferences(updated)
                == validate_complete_profile(preferences),
                "All normalized preferences persisted"
            )

            # TEST 15

            check(
                get_customer_profile(customer_one)
                == updated,
                "Updated profile retrieved from database"
            )

            # TEST 16

            check(
                update_customer_profile(
                    customer_one,
                    preferences
                ) == updated,
                "Identical update preserves profile"
            )

            # TEST 17

            check(
                count_profiles(customer_one) == 1,
                "Repeated update creates no duplicate"
            )

            # TEST 18

            second_profile = get_customer_profile(
                customer_two
            )

            check(
                extract_profile_preferences(second_profile)
                == get_default_profile_preferences(),
                "Second customer has independent defaults"
            )

            # TEST 19

            check(
                preferences == create_sample_preferences(),
                "Original input dictionary unchanged"
            )

            # TEST 20

            returned_profile = get_customer_profile(
                customer_one
            )

            returned_profile["allergens"].clear()

            check(
                get_customer_profile(
                    customer_one
                )["allergens"] == ["peanut"],
                "Returned list mutation does not affect database"
            )

            # TEST 21

            original_created_at = updated["created_at"]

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

            unchanged = update_customer_profile(
                customer_one,
                preferences
            )

            check(
                unchanged["updated_at"]
                == "2000-01-01 00:00:00",
                "Identical update preserves timestamp"
            )

            # TEST 22

            replacement = create_sample_preferences()

            replacement["preferred_city"] = "Mumbai"

            replacement["preferred_budget"] = 800.0

            replacement["max_spice"] = 3

            replaced = update_customer_profile(
                customer_one,
                replacement
            )

            check(
                replaced["preferred_city"] == "Mumbai"
                and replaced["preferred_budget"] == 800.0
                and replaced["max_spice"] == 3,
                "Complete replacement persisted"
            )

            # TEST 23

            check(
                replaced["created_at"]
                == original_created_at,
                "Creation timestamp preserved"
            )

            # TEST 24

            check(
                replaced["updated_at"]
                != "2000-01-01 00:00:00",
                "Update timestamp refreshed"
            )

            # TEST 25

            check(
                get_customer_profile(customer_two)
                == second_profile,
                "Other customer profile unchanged"
            )

            # TEST 26

            conn = get_connection()

            try:

                stored = conn.execute(

                    """
                    SELECT allergens,
                           disliked_ingredients,
                           jain_only

                    FROM customer_profiles

                    WHERE user_id = ?
                    """,

                    (customer_one,)

                ).fetchone()

                check(
                    json.loads(stored["allergens"])
                    == ["peanut"],
                    "Allergens stored as JSON"
                )

                # TEST 27

                check(
                    json.loads(
                        stored["disliked_ingredients"]
                    ) == ["mushroom"],
                    "Disliked ingredients stored as JSON"
                )

                # TEST 28

                check(
                    type(stored["jain_only"]) is int
                    and stored["jain_only"] == 1,
                    "Jain flag stored as integer"
                )

            finally:

                conn.close()

            # TESTS 29-37

            for field in create_sample_preferences():

                incomplete = create_sample_preferences()

                del incomplete[field]

                check(
                    expect_error(
                        ValueError,
                        update_customer_profile,
                        customer_one,
                        incomplete
                    ),
                    f"Missing field rejected: {field}"
                )

            # TESTS 38-41

            for field in (

                "user_id",

                "created_at",

                "updated_at",

                "password_hash",

            ):

                protected = create_sample_preferences()

                protected[field] = "unauthorized"

                check(
                    expect_error(
                        ValueError,
                        update_customer_profile,
                        customer_one,
                        protected
                    ),
                    f"Protected field rejected: {field}"
                )

            # TEST 42

            unknown_field = create_sample_preferences()

            unknown_field["unknown_field"] = "invalid"

            check(
                expect_error(
                    ValueError,
                    update_customer_profile,
                    customer_one,
                    unknown_field
                ),
                "Unknown preference field rejected"
            )

            # TESTS 43-46

            for invalid_input in (

                None,

                [],

                "invalid",

                {},

            ):

                check(
                    expect_error(
                        ValueError,
                        update_customer_profile,
                        customer_one,
                        invalid_input
                    ),
                    f"Invalid preference input rejected: "
                    f"{invalid_input!r}"
                )

            # TESTS 47-55

            invalid_preferences = [

                ("preferred_city", "Hapur"),

                ("diet", "invalid-diet"),

                ("allergens", ["unknown-allergen"]),

                ("disliked_ingredients", 123),

                ("jain_only", 123),

                ("max_spice", 6),

                ("preferred_budget", -500),

                ("min_rating", 6),

                ("preferred_platform", "unknown"),

            ]

            for field, value in invalid_preferences:

                invalid = create_sample_preferences()

                invalid[field] = value

                check(
                    expect_error(
                        ValueError,
                        update_customer_profile,
                        customer_one,
                        invalid
                    ),
                    f"Invalid {field} rejected"
                )

            # TEST 56

            incompatible = create_sample_preferences()

            incompatible["diet"] = "nonveg"

            incompatible["jain_only"] = True

            check(
                expect_error(
                    ValueError,
                    update_customer_profile,
                    customer_one,
                    incompatible
                ),
                "Incompatible Jain and diet rejected"
            )

            # TEST 57

            check(
                get_customer_profile(customer_one)
                == replaced,
                "Invalid updates leave saved profile unchanged"
            )

            # TEST 58

            check(
                expect_error(
                    InvalidProfileCustomerError,
                    update_customer_profile,
                    "invalid-id",
                    preferences
                ),
                "Invalid customer ID rejected"
            )

            # TEST 59

            check(
                expect_error(
                    ProfileCustomerNotFoundError,
                    update_customer_profile,
                    unknown_customer,
                    preferences
                ),
                "Unknown customer rejected"
            )

            # TEST 60

            check(
                count_profiles(unknown_customer) == 0,
                "Unknown customer profile not created"
            )

            # TEST 61

            check(
                expect_error(
                    InactiveProfileCustomerError,
                    update_customer_profile,
                    inactive_customer,
                    preferences
                ),
                "Inactive customer rejected"
            )

            # TEST 62

            check(
                count_profiles(inactive_customer) == 0,
                "Inactive customer profile not created"
            )

            # TEST 63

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
                    update_customer_profile,
                    customer_one,
                    preferences
                ),
                "Inactive existing customer update rejected"
            )

            # TEST 64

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
                == replaced,
                "Reactivated customer preferences preserved"
            )

            # TEST 65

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
                    update_customer_profile,
                    customer_one,
                    preferences
                ),
                "Corrupted existing profile rejected"
            )

            # TEST 66

            conn = get_connection()

            try:

                corrupted_value = conn.execute(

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
                corrupted_value == "invalid-json",
                "Corrupted allergens not silently overwritten"
            )

            # TEST 67

            execute_sql(

                """
                UPDATE customer_profiles

                SET allergens = ?

                WHERE user_id = ?
                """,

                (
                    json.dumps(["peanut"]),
                    customer_one,
                )

            )

            check(
                get_customer_profile(customer_one)
                == replaced,
                "Explicitly repaired profile retrieved"
            )

            # TEST 68

            with patch(

                "app.transaction_manager.get_connection",

                side_effect=sqlite3.OperationalError(
                    "Simulated connection failure"
                )

            ):

                check(
                    expect_error(
                        ProfileDatabaseError,
                        update_customer_profile,
                        customer_one,
                        preferences
                    ),
                    "Connection failure translated correctly"
                )

            # TEST 69

            with patch(

                "app.profile_service."
                "serialize_customer_profile",

                side_effect=RuntimeError(
                    "Simulated serialization failure"
                )

            ):

                check(
                    expect_error(
                        RuntimeError,
                        update_customer_profile,
                        rollback_customer,
                        preferences
                    ),
                    "Initialization failure propagated"
                )

            # TEST 70

            check(
                count_profiles(rollback_customer) == 0,
                "Failed initialization rolled back"
            )

            # TEST 71

            from app.profile_service import (
                serialize_customer_profile,
            )

            original_serializer = (
                serialize_customer_profile
            )

            call_count = 0

            def fail_after_update(row):

                nonlocal call_count

                call_count += 1

                if call_count == 2:

                    raise RuntimeError(
                        "Simulated post-update failure"
                    )

                return original_serializer(row)

            with patch(

                "app.profile_service."
                "serialize_customer_profile",

                side_effect=fail_after_update

            ):

                check(
                    expect_error(
                        RuntimeError,
                        update_customer_profile,
                        customer_one,
                        preferences
                    ),
                    "Post-update failure propagated"
                )

            # TEST 72

            check(
                get_customer_profile(customer_one)
                == replaced,
                "Failed database update rolled back"
            )

            # TEST 73

            conn = get_connection()

            try:

                conn.execute("BEGIN IMMEDIATE")

                internal_result = (
                    write_customer_profile_preferences(
                        conn,
                        customer_one,
                        preferences
                    )
                )

                check(
                    extract_profile_preferences(
                        internal_result
                    ) == validate_complete_profile(
                        preferences
                    ),
                    "Internal update helper works"
                )

                conn.rollback()

            finally:

                conn.close()

            # TEST 74

            check(
                get_customer_profile(customer_one)
                == replaced,
                "Internal helper respects caller rollback"
            )

            # TEST 75

            recovered = update_customer_profile(
                customer_one,
                preferences
            )

            check(
                extract_profile_preferences(recovered)
                == validate_complete_profile(preferences),
                "Update succeeds after rollback"
            )

            # TEST 76

            defaults = get_default_profile_preferences()

            cleared = update_customer_profile(
                customer_one,
                defaults
            )

            check(
                extract_profile_preferences(cleared)
                == defaults,
                "Complete update supports default preferences"
            )

            # TEST 77

            check(
                cleared["preferred_budget"] is None
                and cleared["allergens"] == []
                and cleared["jain_only"] is False,
                "Optional preferences cleared correctly"
            )

            # TEST 78

            check(
                cleared["created_at"]
                == original_created_at,
                "Original creation timestamp retained"
            )

            # TEST 79

            check(
                get_customer_profile(customer_two)
                == second_profile,
                "Second customer remains unchanged"
            )

            # TEST 80

            check(
                count_profiles() == 2,
                "Expected profile count verified"
            )

            conn = get_connection()

            try:

                # TEST 81

                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM users"
                    ).fetchone()[0] == 4,
                    "Customer account count unchanged"
                )

                # TEST 82

                check(
                    conn.execute(
                        "PRAGMA foreign_keys"
                    ).fetchone()[0] == 1,
                    "Foreign keys enabled"
                )

                # TEST 83

                check(
                    conn.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0] == "ok",
                    "Temporary database integrity verified"
                )

                # TEST 84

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

    # TEST 85

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )

    # TEST 86

    check(
        not temporary_db_path.exists(),
        "Temporary database removed"
    )

    # TEST 87

    check(
        calculate_database_hash(original_db_path)
        == original_hash,
        "Original database unchanged"
    )

    assert passed == 87, (
        f"Unexpected test count: {passed}"
    )

    print("\n" + "=" * 65)

    print(
        f"ALL {passed} COMPLETE CUSTOMER "
        f"PROFILE UPDATE TESTS PASSED"
    )

    print("=" * 65)


if __name__ == "__main__":

    run_tests()