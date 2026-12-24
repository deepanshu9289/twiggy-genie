import json

import sqlite3

from pathlib import Path

from tempfile import TemporaryDirectory

from unittest.mock import patch

from concurrent.futures import ThreadPoolExecutor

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
    PROFILE_DATABASE_FIELDS,
    InvalidProfileCustomerError,
    ProfileCustomerNotFoundError,
    InactiveProfileCustomerError,
    ProfileDatabaseError,
    ProfileDataIntegrityError,
    ensure_customer_profile,
    get_customer_profile,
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


    print("\nCUSTOMER PROFILE RETRIEVAL TESTS")

    print("=" * 65)


    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (
            Path(temporary_directory)
            / "profile_retrieval_test.db"
        )


        try:

            database.DB_PATH = temporary_db_path


            create_users_table()

            create_customer_profile_tables()


            customer_one = str(uuid4())

            customer_two = str(uuid4())

            inactive_customer = str(uuid4())

            unknown_customer = str(uuid4())

            concurrent_customer = str(uuid4())

            rollback_customer = str(uuid4())


            conn = get_connection()


            try:

                for user_id in (

                    customer_one,

                    customer_two,

                    concurrent_customer,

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


            # TEST 2

            first_profile = get_customer_profile(
                customer_one
            )

            check(
                first_profile["user_id"] == customer_one,
                "Missing profile automatically initialized"
            )


            # TEST 3

            check(
                count_profiles(customer_one) == 1,
                "Exactly one profile created"
            )


            # TEST 4

            check(
                extract_profile_preferences(first_profile)
                == get_default_profile_preferences(),
                "Default preferences returned correctly"
            )


            # TEST 5

            check(
                set(first_profile)
                == set(PROFILE_DATABASE_FIELDS),
                "All twelve expected fields returned"
            )


            # TEST 6

            check(
                get_customer_profile(customer_one)
                == first_profile,
                "Existing profile retrieved correctly"
            )


            # TEST 7

            check(
                count_profiles(customer_one) == 1,
                "Repeated retrieval creates no duplicate"
            )


            # TEST 8

            check(
                get_customer_profile(customer_one.upper())
                == first_profile,
                "Uppercase customer UUID normalized"
            )


            # TEST 9

            check(
                get_customer_profile(
                    f"  {customer_one}  "
                ) == first_profile,
                "Customer UUID whitespace normalized"
            )


            # TEST 10

            second_profile = get_customer_profile(
                customer_two
            )

            check(
                second_profile["user_id"] == customer_two,
                "Second customer retrieved independently"
            )


            # TEST 11

            check(
                count_profiles() == 2,
                "Two independent profiles exist"
            )


            # TEST 12

            execute_sql(

                """
                UPDATE customer_profiles

                SET preferred_city = ?,
                    diet = ?,
                    allergens = ?,
                    disliked_ingredients = ?,
                    jain_only = ?,
                    max_spice = ?,
                    preferred_budget = ?,
                    min_rating = ?,
                    preferred_platform = ?

                WHERE user_id = ?
                """,

                (

                    "Delhi",

                    "veg",

                    json.dumps(["peanut"]),

                    json.dumps(["mushroom"]),

                    1,

                    2,

                    500.0,

                    4.5,

                    "swiggy",

                    customer_one,

                )

            )


            saved_profile = get_customer_profile(
                customer_one
            )


            check(
                saved_profile["preferred_city"] == "Delhi",
                "Saved city retrieved"
            )


            # TEST 13

            check(
                saved_profile["diet"] == "veg",
                "Saved diet retrieved"
            )


            # TEST 14

            check(
                saved_profile["allergens"] == ["peanut"],
                "Saved allergies retrieved"
            )


            # TEST 15

            check(
                saved_profile["disliked_ingredients"]
                == ["mushroom"],
                "Saved disliked ingredients retrieved"
            )


            # TEST 16

            check(
                saved_profile["jain_only"] is True,
                "Saved Jain preference retrieved"
            )


            # TEST 17

            check(
                saved_profile["max_spice"] == 2,
                "Saved spice preference retrieved"
            )


            # TEST 18

            check(
                saved_profile["preferred_budget"] == 500.0,
                "Saved budget retrieved"
            )


            # TEST 19

            check(
                saved_profile["min_rating"] == 4.5,
                "Saved minimum rating retrieved"
            )


            # TEST 20

            check(
                saved_profile["preferred_platform"] == "swiggy",
                "Saved platform retrieved"
            )


            # TEST 21

            check(
                get_customer_profile(customer_one)
                == saved_profile,
                "Repeated retrieval preserves preferences"
            )


            # TEST 22

            check(
                get_customer_profile(customer_two)
                == second_profile,
                "Other customer preferences unchanged"
            )


            # TEST 23

            modified_profile = get_customer_profile(
                customer_one
            )

            modified_profile["allergens"].clear()


            check(
                get_customer_profile(
                    customer_one
                )["allergens"] == ["peanut"],
                "Returned list mutation does not change database"
            )


            # TEST 24

            modified_profile["preferred_budget"] = 999.0


            check(
                get_customer_profile(
                    customer_one
                )["preferred_budget"] == 500.0,
                "Returned dictionary mutation does not change database"
            )


            # TEST 25

            sensitive_fields = {

                "password",

                "password_hash",

                "email",

                "access_token",

                "refresh_token",

                "is_active",

            }


            check(
                not (
                    sensitive_fields
                    & set(saved_profile)
                ),
                "Sensitive account fields excluded"
            )


            # TEST 26

            with patch(

                "app.profile_service.ensure_customer_profile",

                wraps=ensure_customer_profile

            ) as initializer:

                retrieved = get_customer_profile(
                    customer_one
                )

                initializer.assert_not_called()


                check(
                    retrieved == saved_profile,
                    "Existing profile does not require initialization"
                )


            # TEST 27

            from app.transaction_manager import (
                database_transaction,
            )


            with patch(

                "app.profile_service.database_transaction",

                wraps=database_transaction

            ) as transaction_mock:

                retrieved = get_customer_profile(
                    customer_one
                )

                transaction_mock.assert_called_once_with(
                    write=False
                )


                check(
                    retrieved == saved_profile,
                    "Existing profile uses read transaction"
                )


            # TEST 28

            check(
                expect_error(
                    InvalidProfileCustomerError,
                    get_customer_profile,
                    "invalid-id"
                ),
                "Invalid customer ID rejected"
            )


            # TEST 29

            check(
                expect_error(
                    InvalidProfileCustomerError,
                    get_customer_profile,
                    None
                ),
                "Missing customer ID rejected"
            )


            # TEST 30

            check(
                expect_error(
                    InvalidProfileCustomerError,
                    get_customer_profile,
                    True
                ),
                "Boolean customer ID rejected"
            )


            # TEST 31

            check(
                expect_error(
                    InvalidProfileCustomerError,
                    get_customer_profile,
                    "' OR 1=1 --"
                ),
                "SQL injection input rejected"
            )


            # TEST 32

            check(
                expect_error(
                    ProfileCustomerNotFoundError,
                    get_customer_profile,
                    unknown_customer
                ),
                "Unknown customer rejected"
            )


            # TEST 33

            check(
                count_profiles(unknown_customer) == 0,
                "Unknown customer profile not created"
            )


            # TEST 34

            check(
                expect_error(
                    InactiveProfileCustomerError,
                    get_customer_profile,
                    inactive_customer
                ),
                "Inactive customer rejected"
            )


            # TEST 35

            check(
                count_profiles(inactive_customer) == 0,
                "Inactive customer profile not created"
            )


            # TEST 36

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
                    get_customer_profile,
                    customer_one
                ),
                "Inactive existing customer rejected"
            )


            # TEST 37

            check(
                count_profiles(customer_one) == 1,
                "Inactive customer's profile preserved"
            )


            # TEST 38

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


            # TEST 39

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
                    get_customer_profile,
                    customer_one
                ),
                "Corrupted allergen data rejected"
            )


            # TEST 40

            conn = get_connection()

            try:

                stored_value = conn.execute(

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
                stored_value == "invalid-json",
                "Corrupted allergies not silently cleared"
            )


            # TEST 41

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
                == saved_profile,
                "Repaired profile retrieved successfully"
            )


            # TEST 42

            with patch(

                "app.transaction_manager.get_connection",

                side_effect=sqlite3.OperationalError(
                    "Simulated connection failure"
                )

            ):

                check(
                    expect_error(
                        ProfileDatabaseError,
                        get_customer_profile,
                        customer_one
                    ),
                    "Connection failure translated correctly"
                )


            # TEST 43

            with patch(

                "app.profile_service.get_customer_profile_row",

                side_effect=sqlite3.OperationalError(
                    "Simulated query failure"
                )

            ):

                check(
                    expect_error(
                        ProfileDatabaseError,
                        get_customer_profile,
                        customer_one
                    ),
                    "Query failure translated correctly"
                )


            # TEST 44

            with patch(

                "app.profile_service.serialize_customer_profile",

                side_effect=RuntimeError(
                    "Simulated serialization failure"
                )

            ):

                check(
                    expect_error(
                        RuntimeError,
                        get_customer_profile,
                        rollback_customer
                    ),
                    "Initialization failure propagated"
                )


            # TEST 45

            check(
                count_profiles(rollback_customer) == 0,
                "Failed retrieval initialization rolled back"
            )


            # TEST 46

            check(
                get_customer_profile(
                    rollback_customer
                )["user_id"] == rollback_customer,
                "Retrieval succeeds after rollback"
            )


            # TEST 47

            with ThreadPoolExecutor(
                max_workers=8
            ) as executor:

                results = list(

                    executor.map(

                        get_customer_profile,

                        [concurrent_customer] * 8

                    )

                )


            check(
                len(results) == 8,
                "Eight concurrent retrievals completed"
            )


            # TEST 48

            check(
                all(
                    result == results[0]
                    for result in results
                ),
                "Concurrent retrievals return identical profiles"
            )


            # TEST 49

            check(
                count_profiles(concurrent_customer) == 1,
                "Concurrent retrieval creates no duplicates"
            )


            # TEST 50

            check(
                count_profiles() == 4,
                "Expected total profile count verified"
            )


            conn = get_connection()


            try:

                # TEST 51

                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM users"
                    ).fetchone()[0] == 5,
                    "Customer account count unchanged"
                )


                # TEST 52

                check(
                    conn.execute(
                        "PRAGMA foreign_keys"
                    ).fetchone()[0] == 1,
                    "Foreign keys enabled"
                )


                # TEST 53

                check(
                    conn.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0] == "ok",
                    "Temporary database integrity verified"
                )


                # TEST 54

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


    # TEST 55

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )


    # TEST 56

    check(
        not temporary_db_path.exists(),
        "Temporary database removed"
    )


    # TEST 57

    check(
        calculate_database_hash(original_db_path)
        == original_hash,
        "Original database unchanged"
    )


    assert passed == 57, (
        f"Unexpected test count: {passed}"
    )


    print("\n" + "=" * 65)

    print(
        f"ALL {passed} CUSTOMER PROFILE RETRIEVAL TESTS PASSED"
    )

    print("=" * 65)


if __name__ == "__main__":

    run_tests()
    