import sqlite3

from pathlib import Path

from tempfile import TemporaryDirectory

from concurrent.futures import ThreadPoolExecutor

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
)

from app.profile_service import (
    InvalidProfileCustomerError,
    ProfileCustomerNotFoundError,
    InactiveProfileCustomerError,
    ProfileDatabaseError,
    ProfileDataIntegrityError,
    ensure_customer_profile,
    ensure_customer_profile_row,
    extract_profile_preferences,
)

from test_profile_service_foundation import (
    calculate_database_hash,
    create_test_customer,
    expect_error,
)


def count_profiles(user_id=None):

    conn = get_connection()

    try:

        if user_id is None:

            return conn.execute(
                "SELECT COUNT(*) FROM customer_profiles"
            ).fetchone()[0]


        return conn.execute(

            """
            SELECT COUNT(*)

            FROM customer_profiles

            WHERE user_id = ?
            """,

            (user_id,)

        ).fetchone()[0]


    finally:

        conn.close()


def execute_sql(query, parameters=()):

    conn = get_connection()

    try:

        conn.execute(
            query,
            parameters
        )

        conn.commit()


    finally:

        conn.close()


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


    print("\nPROFILE INITIALIZATION TESTS")

    print("=" * 65)


    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (
            Path(temporary_directory)
            / "profile_initialization_test.db"
        )


        try:

            database.DB_PATH = temporary_db_path


            create_users_table()

            create_customer_profile_tables()


            customer_one = str(uuid4())

            customer_two = str(uuid4())

            inactive_customer = str(uuid4())

            rollback_customer = str(uuid4())

            concurrent_customer = str(uuid4())

            unknown_customer = str(uuid4())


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

            profile = ensure_customer_profile(
                customer_one
            )

            check(
                profile["user_id"] == customer_one,
                "Profile initialized for correct customer"
            )


            # TEST 3

            check(
                count_profiles(customer_one) == 1,
                "Exactly one profile created"
            )


            # TEST 4

            check(
                extract_profile_preferences(profile)
                == get_default_profile_preferences(),
                "All default preferences are correct"
            )


            # TEST 5

            check(
                len(profile) == 12,
                "Initialized profile has twelve fields"
            )


            # TEST 6

            check(
                bool(profile["created_at"]),
                "Creation timestamp generated"
            )


            # TEST 7

            check(
                bool(profile["updated_at"]),
                "Update timestamp generated"
            )


            # TEST 8

            repeated = ensure_customer_profile(
                customer_one
            )

            check(
                repeated == profile,
                "Repeated initialization is idempotent"
            )


            # TEST 9

            check(
                count_profiles(customer_one) == 1,
                "Repeated initialization creates no duplicate"
            )


            # TEST 10

            check(
                ensure_customer_profile(
                    customer_one.upper()
                ) == profile,
                "Uppercase customer UUID normalized"
            )


            # TEST 11

            check(
                ensure_customer_profile(
                    f"  {customer_one}  "
                ) == profile,
                "Customer UUID whitespace normalized"
            )


            # TEST 12

            second_profile = ensure_customer_profile(
                customer_two
            )

            check(
                second_profile["user_id"] == customer_two,
                "Second customer initialized independently"
            )


            # TEST 13

            check(
                count_profiles() == 2,
                "Two independent profiles exist"
            )


            # TEST 14

            profile["allergens"].append("peanut")

            check(
                second_profile["allergens"] == [],
                "Customer preference lists are independent"
            )


            # TEST 15

            check(
                ensure_customer_profile(
                    customer_one
                )["allergens"] == [],
                "Returned dictionary mutation does not alter database"
            )


            # TEST 16

            execute_sql(

                """
                UPDATE customer_profiles

                SET preferred_city = ?,
                    diet = ?,
                    allergens = ?,
                    preferred_budget = ?,
                    min_rating = ?,
                    preferred_platform = ?

                WHERE user_id = ?
                """,

                (
                    "Delhi",
                    "veg",
                    '["peanut"]',
                    500.0,
                    4.5,
                    "swiggy",
                    customer_one,
                )

            )


            saved = ensure_customer_profile(
                customer_one
            )

            check(
                saved["preferred_city"] == "Delhi",
                "Existing city preference preserved"
            )


            # TEST 17

            check(
                saved["diet"] == "veg",
                "Existing diet preference preserved"
            )


            # TEST 18

            check(
                saved["allergens"] == ["peanut"],
                "Existing allergen preference preserved"
            )


            # TEST 19

            check(
                saved["preferred_budget"] == 500.0,
                "Existing budget preference preserved"
            )


            # TEST 20

            check(
                saved["min_rating"] == 4.5,
                "Existing rating preference preserved"
            )


            # TEST 21

            check(
                saved["preferred_platform"] == "swiggy",
                "Existing platform preference preserved"
            )


            # TEST 22

            check(
                ensure_customer_profile(
                    customer_one
                ) == saved,
                "Existing profile is not overwritten"
            )


            # TEST 23

            check(
                ensure_customer_profile(
                    customer_two
                ) == second_profile,
                "Other customer profile remains unchanged"
            )


            # TEST 24

            check(
                expect_error(
                    InvalidProfileCustomerError,
                    ensure_customer_profile,
                    "invalid-id"
                ),
                "Invalid customer ID rejected"
            )


            # TEST 25

            check(
                expect_error(
                    InvalidProfileCustomerError,
                    ensure_customer_profile,
                    None
                ),
                "Missing customer ID rejected"
            )


            # TEST 26

            check(
                expect_error(
                    ProfileCustomerNotFoundError,
                    ensure_customer_profile,
                    unknown_customer
                ),
                "Unknown customer rejected"
            )


            # TEST 27

            check(
                count_profiles(unknown_customer) == 0,
                "Unknown customer profile not created"
            )


            # TEST 28

            check(
                expect_error(
                    InactiveProfileCustomerError,
                    ensure_customer_profile,
                    inactive_customer
                ),
                "Inactive customer rejected"
            )


            # TEST 29

            check(
                count_profiles(inactive_customer) == 0,
                "Inactive customer profile not created"
            )


            # TEST 30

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
                    ensure_customer_profile,
                    customer_one
                ),
                "Inactive existing profile access rejected"
            )


            # TEST 31

            check(
                count_profiles(customer_one) == 1,
                "Inactive customer's saved profile preserved"
            )


            # TEST 32

            execute_sql(

                """
                UPDATE users

                SET is_active = 1

                WHERE id = ?
                """,

                (customer_one,)

            )

            check(
                ensure_customer_profile(
                    customer_one
                ) == saved,
                "Reactivated customer preferences preserved"
            )


            # TEST 33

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
                    ensure_customer_profile,
                    customer_one
                ),
                "Corrupted existing profile rejected"
            )


            # TEST 34

            conn = get_connection()

            try:

                stored_allergens = conn.execute(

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
                stored_allergens == "invalid-json",
                "Corrupted data not silently overwritten"
            )


            # TEST 35

            execute_sql(

                """
                UPDATE customer_profiles

                SET allergens = ?

                WHERE user_id = ?
                """,

                (
                    '["peanut"]',
                    customer_one,
                )

            )

            check(
                ensure_customer_profile(
                    customer_one
                ) == saved,
                "Explicitly repaired profile retrieved"
            )


            # TEST 36

            with patch(

                "app.profile_service.serialize_customer_profile",

                side_effect=RuntimeError(
                    "Simulated serialization failure"
                )

            ):

                check(
                    expect_error(
                        RuntimeError,
                        ensure_customer_profile,
                        rollback_customer
                    ),
                    "Serialization failure propagated"
                )


            # TEST 37

            check(
                count_profiles(rollback_customer) == 0,
                "Failed initialization rolled back"
            )


            # TEST 38

            with patch(

                "app.profile_service.serialize_customer_profile",

                side_effect=sqlite3.OperationalError(
                    "Simulated database failure"
                )

            ):

                check(
                    expect_error(
                        ProfileDatabaseError,
                        ensure_customer_profile,
                        rollback_customer
                    ),
                    "SQLite error translated correctly"
                )


            # TEST 39

            check(
                count_profiles(rollback_customer) == 0,
                "SQLite failure leaves no partial profile"
            )


            # TEST 40

            with patch(

                "app.transaction_manager.get_connection",

                side_effect=sqlite3.OperationalError(
                    "Simulated connection failure"
                )

            ):

                check(
                    expect_error(
                        ProfileDatabaseError,
                        ensure_customer_profile,
                        rollback_customer
                    ),
                    "Connection failure handled correctly"
                )


            # TEST 41

            conn = get_connection()

            try:

                conn.execute("BEGIN IMMEDIATE")

                row = ensure_customer_profile_row(
                    conn,
                    rollback_customer
                )

                check(
                    row["user_id"] == rollback_customer,
                    "Internal initialization helper works"
                )

                conn.rollback()


            finally:

                conn.close()


            # TEST 42

            check(
                count_profiles(rollback_customer) == 0,
                "Internal helper respects caller rollback"
            )


            # TEST 43

            recovered = ensure_customer_profile(
                rollback_customer
            )

            check(
                recovered["user_id"] == rollback_customer,
                "Initialization succeeds after rollback"
            )


            # TEST 44

            with ThreadPoolExecutor(
                max_workers=8
            ) as executor:

                concurrent_results = list(

                    executor.map(

                        ensure_customer_profile,

                        [concurrent_customer] * 8

                    )

                )


            check(
                len(concurrent_results) == 8,
                "Eight concurrent requests completed"
            )


            # TEST 45

            check(
                all(
                    result == concurrent_results[0]
                    for result in concurrent_results
                ),
                "Concurrent requests return identical profiles"
            )


            # TEST 46

            check(
                count_profiles(concurrent_customer) == 1,
                "Concurrent initialization creates one profile"
            )


            # TEST 47

            check(
                count_profiles() == 4,
                "Expected total profile count verified"
            )


            # TEST 48

            conn = get_connection()

            try:

                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM users"
                    ).fetchone()[0] == 5,
                    "Customer account count unchanged"
                )


                # TEST 49

                check(
                    conn.execute(
                        "PRAGMA foreign_keys"
                    ).fetchone()[0] == 1,
                    "Foreign keys enabled"
                )


                # TEST 50

                check(
                    conn.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0] == "ok",
                    "Temporary database integrity verified"
                )


                # TEST 51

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


    # TEST 52

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )


    # TEST 53

    check(
        not temporary_db_path.exists(),
        "Temporary database removed"
    )


    # TEST 54

    check(
        calculate_database_hash(original_db_path)
        == original_hash,
        "Original database unchanged"
    )


    assert passed == 54, (
        f"Unexpected test count: {passed}"
    )


    print("\n" + "=" * 65)

    print(
        f"ALL {passed} PROFILE INITIALIZATION TESTS PASSED"
    )

    print("=" * 65)


if __name__ == "__main__":

    run_tests()