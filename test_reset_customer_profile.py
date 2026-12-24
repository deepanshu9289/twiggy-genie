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
    PROFILE_EDITABLE_FIELDS,
    get_default_profile_preferences,
)

from app.profile_service import (
    InvalidProfileCustomerError,
    ProfileCustomerNotFoundError,
    InactiveProfileCustomerError,
    ProfileDatabaseError,
    ProfileDataIntegrityError,
    ProfileResetConfirmationError,
    get_customer_profile,
    update_customer_profile,
    update_customer_profile_partial,
    reset_customer_profile,
    extract_profile_preferences,
    serialize_customer_profile,
)

from app.address_service import (
    add_address,
    get_addresses,
    get_default_address,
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

from test_complete_address import (
    create_sample_address,
)


def get_account_snapshot(user_id):

    conn = get_connection()

    try:

        row = conn.execute(
            """
            SELECT *
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

        return dict(row) if row is not None else None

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


    print("\nCUSTOMER PROFILE RESET TESTS")

    print("=" * 65)


    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (
            Path(temporary_directory)
            / "profile_reset_test.db"
        )


        try:

            database.DB_PATH = temporary_db_path

            create_users_table()

            create_customer_profile_tables()


            customer_one = str(uuid4())

            customer_two = str(uuid4())

            inactive_customer = str(uuid4())

            unknown_customer = str(uuid4())

            missing_customer = str(uuid4())

            concurrent_customer = str(uuid4())


            conn = get_connection()


            try:

                for user_id in (

                    customer_one,

                    customer_two,

                    missing_customer,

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

            original_profile = update_customer_profile(
                customer_one,
                create_sample_preferences()
            )

            check(
                original_profile["allergens"] == ["peanut"],
                "Customized profile created"
            )


            # TEST 3

            second_profile = update_customer_profile(
                customer_two,
                create_sample_preferences()
            )

            check(
                count_profiles() == 2,
                "Independent customer profiles created"
            )


            # TEST 4

            account_before = get_account_snapshot(
                customer_one
            )

            check(
                account_before["id"] == customer_one,
                "Customer account snapshot captured"
            )


            # TEST 5

            address_one = create_sample_address()

            address_one["label"] = "Home"

            add_address(
                customer_one,
                address_one
            )

            address_two = create_sample_address()

            address_two["label"] = "Office"

            add_address(
                customer_one,
                address_two
            )

            addresses_before = get_addresses(
                customer_one
            )

            check(
                addresses_before["total_addresses"] == 2,
                "Two delivery addresses created"
            )


            # TEST 6

            default_address_before = get_default_address(
                customer_one
            )

            check(
                default_address_before is not None,
                "Default delivery address exists"
            )


            # TEST 7

            check(
                expect_error(
                    ProfileResetConfirmationError,
                    reset_customer_profile,
                    customer_one
                ),
                "Missing reset confirmation rejected"
            )


            # TESTS 8-17

            invalid_confirmations = [

                False,

                None,

                0,

                1,

                1.0,

                "true",

                "yes",

                "True",

                [],

                {},

            ]


            for confirmation in invalid_confirmations:

                check(
                    expect_error(
                        ProfileResetConfirmationError,
                        reset_customer_profile,
                        customer_one,
                        confirmation
                    ),
                    f"Invalid confirmation rejected: "
                    f"{confirmation!r}"
                )


            # TEST 18

            check(
                get_customer_profile(customer_one)
                == original_profile,
                "Unconfirmed resets preserve all preferences"
            )


            # TEST 19

            check(
                expect_error(
                    ProfileResetConfirmationError,
                    reset_customer_profile,
                    missing_customer
                ),
                "Unconfirmed missing profile reset rejected"
            )


            # TEST 20

            check(
                count_profiles(missing_customer) == 0,
                "Unconfirmed reset creates no profile"
            )


            # TEST 21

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

            reset_profile = reset_customer_profile(
                customer_one,
                confirm=True
            )

            check(
                reset_profile["user_id"] == customer_one,
                "Confirmed reset succeeds"
            )


            # TESTS 22-30

            defaults = get_default_profile_preferences()

            for field in PROFILE_EDITABLE_FIELDS:

                check(
                    reset_profile[field] == defaults[field],
                    f"Default preference restored: {field}"
                )


            # TEST 31

            check(
                extract_profile_preferences(reset_profile)
                == defaults,
                "Complete default profile verified"
            )


            # TEST 32

            check(
                len(reset_profile) == 12,
                "Reset profile contains twelve fields"
            )


            # TEST 33

            check(
                reset_profile["created_at"]
                == original_profile["created_at"],
                "Original creation timestamp preserved"
            )


            # TEST 34

            check(
                reset_profile["updated_at"]
                != "2000-01-01 00:00:00",
                "Reset refreshes update timestamp"
            )


            # TEST 35

            check(
                count_profiles(customer_one) == 1,
                "Reset preserves profile identity"
            )


            # TEST 36

            check(
                get_customer_profile(customer_one)
                == reset_profile,
                "Reset preferences persisted in database"
            )


            # TEST 37

            check(
                get_account_snapshot(customer_one)
                == account_before,
                "Customer account remains unchanged"
            )


            # TEST 38

            check(
                get_addresses(customer_one)
                == addresses_before,
                "All delivery addresses preserved"
            )


            # TEST 39

            check(
                get_default_address(customer_one)
                == default_address_before,
                "Default delivery address preserved"
            )


            # TEST 40

            check(
                get_customer_profile(customer_two)
                == second_profile,
                "Other customer preferences unchanged"
            )


            # TEST 41

            repeated_reset = reset_customer_profile(
                customer_one,
                confirm=True
            )

            check(
                repeated_reset == reset_profile,
                "Repeated reset is idempotent"
            )


            # TEST 42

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

            unchanged_reset = reset_customer_profile(
                customer_one,
                confirm=True
            )

            check(
                unchanged_reset["updated_at"]
                == "2000-01-01 00:00:00",
                "Already default profile preserves timestamp"
            )


            # TEST 43

            initialized = reset_customer_profile(
                missing_customer,
                confirm=True
            )

            check(
                initialized["user_id"] == missing_customer,
                "Confirmed reset initializes missing profile"
            )


            # TEST 44

            check(
                extract_profile_preferences(initialized)
                == defaults,
                "Missing profile initialized with defaults"
            )


            # TEST 45

            check(
                count_profiles(missing_customer) == 1,
                "Missing profile initialized exactly once"
            )


            # TEST 46

            check(
                expect_error(
                    InvalidProfileCustomerError,
                    reset_customer_profile,
                    "invalid-id",
                    True
                ),
                "Invalid customer identity rejected"
            )


            # TEST 47

            check(
                expect_error(
                    ProfileCustomerNotFoundError,
                    reset_customer_profile,
                    unknown_customer,
                    True
                ),
                "Unknown customer rejected"
            )


            # TEST 48

            check(
                count_profiles(unknown_customer) == 0,
                "Unknown customer profile not created"
            )


            # TEST 49

            check(
                expect_error(
                    InactiveProfileCustomerError,
                    reset_customer_profile,
                    inactive_customer,
                    True
                ),
                "Inactive customer rejected"
            )


            # TEST 50

            check(
                count_profiles(inactive_customer) == 0,
                "Inactive customer profile not created"
            )


            # TEST 51

            customized = update_customer_profile(
                customer_one,
                create_sample_preferences()
            )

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
                    reset_customer_profile,
                    customer_one,
                    True
                ),
                "Inactive existing profile reset rejected"
            )


            # TEST 52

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
                == customized,
                "Reactivated customer preferences preserved"
            )


            # TEST 53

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
                    reset_customer_profile,
                    customer_one,
                    True
                ),
                "Corrupted profile reset rejected"
            )


            # TEST 54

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
                "Corrupted allergies not silently cleared"
            )


            # TEST 55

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
                == customized,
                "Explicitly repaired profile retrieved"
            )


            # TEST 56

            with patch(
                "app.transaction_manager.get_connection",
                side_effect=sqlite3.OperationalError(
                    "Simulated connection failure"
                )
            ):

                check(
                    expect_error(
                        ProfileDatabaseError,
                        reset_customer_profile,
                        customer_one,
                        True
                    ),
                    "Connection failure translated correctly"
                )


            # TEST 57

            check(
                get_customer_profile(customer_one)
                == customized,
                "Connection failure preserves preferences"
            )


            # TEST 58

            call_count = 0


            def fail_after_reset(row):

                nonlocal call_count

                call_count += 1

                if call_count == 2:

                    raise RuntimeError(
                        "Simulated post-reset failure"
                    )

                return serialize_customer_profile(row)


            with patch(
                "app.profile_service."
                "serialize_customer_profile",
                side_effect=fail_after_reset
            ):

                check(
                    expect_error(
                        RuntimeError,
                        reset_customer_profile,
                        customer_one,
                        True
                    ),
                    "Post-reset failure propagated"
                )


            # TEST 59

            check(
                get_customer_profile(customer_one)
                == customized,
                "Failed reset completely rolled back"
            )


            # TEST 60

            check(
                get_addresses(customer_one)
                == addresses_before,
                "Failed reset preserves delivery addresses"
            )


            # TEST 61

            recovered = reset_customer_profile(
                customer_one,
                confirm=True
            )

            check(
                extract_profile_preferences(recovered)
                == defaults,
                "Reset succeeds after rollback"
            )


            # TEST 62

            updated_again = update_customer_profile_partial(
                customer_one,
                {
                    "preferred_budget": 700,
                    "allergens": ["peanut"],
                }
            )

            check(
                updated_again["preferred_budget"] == 700.0
                and updated_again["allergens"] == ["peanut"],
                "Preferences can be updated after reset"
            )


            # TEST 63

            fresh_defaults = get_default_profile_preferences()

            check(
                fresh_defaults["allergens"] == []
                and fresh_defaults["preferred_budget"] is None,
                "Default preference template remains unchanged"
            )


            # TEST 64

            update_customer_profile(
                concurrent_customer,
                create_sample_preferences()
            )


            def perform_reset(user_id):

                return reset_customer_profile(
                    user_id,
                    confirm=True
                )


            with ThreadPoolExecutor(
                max_workers=8
            ) as executor:

                results = list(
                    executor.map(
                        perform_reset,
                        [concurrent_customer] * 8
                    )
                )


            check(
                len(results) == 8,
                "Eight concurrent resets completed"
            )


            # TEST 65

            check(
                all(
                    result == results[0]
                    for result in results
                ),
                "Concurrent resets return identical profiles"
            )


            # TEST 66

            check(
                count_profiles(concurrent_customer) == 1,
                "Concurrent resets create no duplicate profile"
            )


            # TEST 67

            check(
                extract_profile_preferences(
                    get_customer_profile(concurrent_customer)
                ) == defaults,
                "Concurrent reset final preferences verified"
            )


            # TEST 68

            check(
                get_customer_profile(customer_two)
                == second_profile,
                "Other customer remains unchanged"
            )


            # TEST 69

            check(
                count_profiles() == 4,
                "Expected total profile count verified"
            )


            conn = get_connection()


            try:

                # TEST 70

                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM users"
                    ).fetchone()[0] == 5,
                    "Customer account count unchanged"
                )


                # TEST 71

                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM customer_addresses"
                    ).fetchone()[0] == 2,
                    "Delivery address count unchanged"
                )


                # TEST 72

                check(
                    conn.execute(
                        """
                        SELECT COUNT(*)
                        FROM customer_addresses
                        WHERE is_default = 1
                        """
                    ).fetchone()[0] == 1,
                    "Default delivery address count unchanged"
                )


                # TEST 73

                check(
                    conn.execute(
                        "PRAGMA foreign_keys"
                    ).fetchone()[0] == 1,
                    "Foreign keys enabled"
                )


                # TEST 74

                check(
                    conn.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0] == "ok",
                    "Temporary database integrity verified"
                )


                # TEST 75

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


    # TEST 76

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )


    # TEST 77

    check(
        not temporary_db_path.exists(),
        "Temporary database removed"
    )


    # TEST 78

    check(
        calculate_database_hash(original_db_path)
        == original_hash,
        "Original database unchanged"
    )


    assert passed == 78, (
        f"Unexpected test count: {passed}"
    )


    print("\n" + "=" * 65)

    print(
        f"ALL {passed} CUSTOMER PROFILE RESET TESTS PASSED"
    )

    print("=" * 65)


if __name__ == "__main__":

    run_tests()