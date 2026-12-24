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

from app.transaction_manager import (
    database_transaction,
)

from app.profile_validation import (
    get_default_profile_preferences,
)

from app.profile_service import (
    ProfileDatabaseError,
    ProfileDataIntegrityError,
    ProfileResetConfirmationError,
    InactiveProfileCustomerError,
    ensure_customer_profile,
    ensure_customer_profile_row,
    get_customer_profile,
    update_customer_profile,
    update_customer_profile_partial,
    reset_customer_profile,
    get_customer_profile_with_address,
    write_customer_profile_preferences,
    serialize_customer_profile,
    extract_profile_preferences,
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


class CommitFailingConnection:
    """
    Simulate a failure before database commit.
    """

    def __init__(self, connection):

        self.connection = connection

        self.rollback_called = False

        self.close_called = False

        self.commit_called = False


    def execute(self, *args, **kwargs):

        return self.connection.execute(
            *args,
            **kwargs
        )


    def commit(self):

        self.commit_called = True

        raise sqlite3.OperationalError(
            "Simulated commit failure"
        )


    def rollback(self):

        self.rollback_called = True

        return self.connection.rollback()


    def close(self):

        self.close_called = True

        return self.connection.close()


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


    print("\nPROFILE TRANSACTION SAFETY TESTS")

    print("=" * 65)


    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (
            Path(temporary_directory)
            / "profile_transaction_test.db"
        )


        try:

            database.DB_PATH = temporary_db_path

            create_users_table()

            create_customer_profile_tables()


            customer_one = str(uuid4())

            customer_two = str(uuid4())

            missing_customer = str(uuid4())

            context_customer = str(uuid4())

            inactive_customer = str(uuid4())


            conn = get_connection()


            try:

                for user_id in (

                    customer_one,

                    customer_two,

                    missing_customer,

                    context_customer,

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


            baseline = update_customer_profile(
                customer_one,
                create_sample_preferences()
            )


            # TEST 2

            check(
                baseline["allergens"] == ["peanut"],
                "Baseline safety preferences created"
            )


            second_profile = get_customer_profile(
                customer_two
            )


            # TEST 3

            check(
                count_profiles() == 2,
                "Two independent profiles created"
            )


            add_address(
                customer_one,
                create_sample_address()
            )


            addresses_before = get_addresses(
                customer_one
            )


            default_before = get_default_address(
                customer_one
            )


            # TEST 4

            check(
                default_before is not None,
                "Default delivery address created"
            )


            # TESTS 5-10
            # Connection failure across all public services

            operations = [

                (
                    ensure_customer_profile,
                    (customer_one,)
                ),

                (
                    get_customer_profile,
                    (customer_one,)
                ),

                (
                    update_customer_profile,
                    (
                        customer_one,
                        create_sample_preferences()
                    )
                ),

                (
                    update_customer_profile_partial,
                    (
                        customer_one,
                        {"preferred_budget": 900}
                    )
                ),

                (
                    reset_customer_profile,
                    (customer_one, True)
                ),

                (
                    get_customer_profile_with_address,
                    (customer_one,)
                ),

            ]


            for operation, arguments in operations:

                with patch(

                    "app.transaction_manager.get_connection",

                    side_effect=sqlite3.OperationalError(
                        "Simulated connection failure"
                    )

                ):

                    check(
                        expect_error(
                            ProfileDatabaseError,
                            operation,
                            *arguments
                        ),
                        f"Connection failure handled: "
                        f"{operation.__name__}"
                    )


            # TEST 11

            check(
                get_customer_profile(customer_one)
                == baseline,
                "Connection failures preserve existing profile"
            )


            # TEST 12
            # Real SQLite INSERT failure

            execute_sql(
                """
                CREATE TRIGGER test_profile_insert_failure
                BEFORE INSERT ON customer_profiles
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Simulated profile insert failure'
                    );
                END
                """
            )


            check(
                expect_error(
                    ProfileDatabaseError,
                    ensure_customer_profile,
                    missing_customer
                ),
                "SQLite initialization failure handled"
            )


            # TEST 13

            check(
                count_profiles(missing_customer) == 0,
                "Failed INSERT creates no profile"
            )


            # TEST 14

            check(
                expect_error(
                    ProfileDatabaseError,
                    update_customer_profile,
                    missing_customer,
                    create_sample_preferences()
                ),
                "Complete update handles INSERT failure"
            )


            # TEST 15

            check(
                expect_error(
                    ProfileDatabaseError,
                    update_customer_profile_partial,
                    missing_customer,
                    {"preferred_budget": 500}
                ),
                "Partial update handles INSERT failure"
            )


            # TEST 16

            check(
                expect_error(
                    ProfileDatabaseError,
                    reset_customer_profile,
                    missing_customer,
                    True
                ),
                "Reset handles INSERT failure"
            )


            # TEST 17

            check(
                expect_error(
                    ProfileDatabaseError,
                    get_customer_profile_with_address,
                    missing_customer
                ),
                "Context handles INSERT failure"
            )


            # TEST 18

            check(
                count_profiles(missing_customer) == 0,
                "All failed initializations leave no profile"
            )


            execute_sql(
                "DROP TRIGGER test_profile_insert_failure"
            )


            # TEST 19
            # Real SQLite UPDATE failure

            execute_sql(
                """
                CREATE TRIGGER test_profile_update_failure
                BEFORE UPDATE ON customer_profiles
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Simulated profile update failure'
                    );
                END
                """
            )


            replacement = create_sample_preferences()

            replacement["preferred_budget"] = 900.0


            check(
                expect_error(
                    ProfileDatabaseError,
                    update_customer_profile,
                    customer_one,
                    replacement
                ),
                "Complete update handles SQL failure"
            )


            # TEST 20

            check(
                get_customer_profile(customer_one)
                == baseline,
                "Failed complete update preserves profile"
            )


            # TEST 21

            check(
                expect_error(
                    ProfileDatabaseError,
                    update_customer_profile_partial,
                    customer_one,
                    {"preferred_budget": 900}
                ),
                "Partial update handles SQL failure"
            )


            # TEST 22

            check(
                get_customer_profile(customer_one)
                == baseline,
                "Failed partial update preserves profile"
            )


            # TEST 23

            check(
                expect_error(
                    ProfileDatabaseError,
                    reset_customer_profile,
                    customer_one,
                    True
                ),
                "Reset handles SQL update failure"
            )


            # TEST 24

            check(
                get_customer_profile(customer_one)
                == baseline,
                "Failed reset preserves safety preferences"
            )


            # TEST 25

            check(
                expect_error(
                    ProfileDatabaseError,
                    update_customer_profile,
                    missing_customer,
                    replacement
                ),
                "New profile update handles SQL failure"
            )


            # TEST 26

            check(
                count_profiles(missing_customer) == 0,
                "Failed update rolls back initial INSERT"
            )


            execute_sql(
                "DROP TRIGGER test_profile_update_failure"
            )


            # TEST 27
            # Serialization failure during initialization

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
                        missing_customer
                    ),
                    "Initialization serialization failure propagated"
                )


            # TEST 28

            check(
                count_profiles(missing_customer) == 0,
                "Serialization failure rolls back initialization"
            )


            # TEST 29
            # Invalid merged profile

            check(
                expect_error(
                    ValueError,
                    update_customer_profile_partial,
                    missing_customer,
                    {"preferred_budget": -500}
                ),
                "Invalid partial update rejected"
            )


            # TEST 30

            check(
                count_profiles(missing_customer) == 0,
                "Invalid partial update leaves no profile"
            )


            # TEST 31

            check(
                expect_error(
                    ValueError,
                    update_customer_profile_partial,
                    customer_one,
                    {
                        "preferred_budget": 900,
                        "min_rating": 10,
                    }
                ),
                "Mixed valid and invalid update rejected"
            )


            # TEST 32

            check(
                get_customer_profile(customer_one)
                == baseline,
                "Invalid mixed update is atomic"
            )


            # TEST 33
            # Failure after SQL UPDATE

            call_count = 0


            def fail_after_update(row):

                nonlocal call_count

                call_count += 1

                if call_count == 2:

                    raise RuntimeError(
                        "Simulated post-update failure"
                    )

                return serialize_customer_profile(row)


            with patch(

                "app.profile_service.serialize_customer_profile",

                side_effect=fail_after_update

            ):

                check(
                    expect_error(
                        RuntimeError,
                        update_customer_profile,
                        customer_one,
                        replacement
                    ),
                    "Post-update failure propagated"
                )


            # TEST 34

            check(
                call_count == 2,
                "Failure injected after database update"
            )


            # TEST 35

            check(
                get_customer_profile(customer_one)
                == baseline,
                "Post-update failure rolls back all changes"
            )


            # TEST 36
            # Post-update verification mismatch

            call_count = 0


            def incorrect_updated_profile(row):

                nonlocal call_count

                call_count += 1

                result = serialize_customer_profile(row)

                if call_count == 2:

                    result["preferred_budget"] = 123.0

                return result


            with patch(

                "app.profile_service.serialize_customer_profile",

                side_effect=incorrect_updated_profile

            ):

                check(
                    expect_error(
                        ProfileDataIntegrityError,
                        update_customer_profile,
                        customer_one,
                        replacement
                    ),
                    "Post-update verification mismatch rejected"
                )


            # TEST 37

            check(
                get_customer_profile(customer_one)
                == baseline,
                "Verification failure rolls back update"
            )


            # TEST 38
            # Commit failure on existing profile update

            failing_connection = CommitFailingConnection(
                get_connection()
            )


            with patch(

                "app.transaction_manager.get_connection",

                return_value=failing_connection

            ):

                check(
                    expect_error(
                        ProfileDatabaseError,
                        update_customer_profile,
                        customer_one,
                        replacement
                    ),
                    "Commit failure translated correctly"
                )


            # TEST 39

            check(
                failing_connection.commit_called,
                "Commit was attempted"
            )


            # TEST 40

            check(
                failing_connection.rollback_called,
                "Commit failure triggers rollback"
            )


            # TEST 41

            check(
                failing_connection.close_called,
                "Failed transaction closes connection"
            )


            # TEST 42

            check(
                get_customer_profile(customer_one)
                == baseline,
                "Failed commit preserves original profile"
            )


            # TEST 43
            # Commit failure during initialization

            failing_connection = CommitFailingConnection(
                get_connection()
            )


            with patch(

                "app.transaction_manager.get_connection",

                return_value=failing_connection

            ):

                check(
                    expect_error(
                        ProfileDatabaseError,
                        ensure_customer_profile,
                        missing_customer
                    ),
                    "Initialization commit failure handled"
                )


            # TEST 44

            check(
                count_profiles(missing_customer) == 0,
                "Failed initialization commit leaves no profile"
            )


            # TEST 45

            check(
                failing_connection.rollback_called
                and failing_connection.close_called,
                "Failed initialization releases connection"
            )


            # TEST 46
            # Context creation failure

            with patch(

                "app.profile_service.build_customer_context",

                side_effect=RuntimeError(
                    "Simulated context creation failure"
                )

            ):

                check(
                    expect_error(
                        RuntimeError,
                        get_customer_profile_with_address,
                        context_customer
                    ),
                    "Context creation failure propagated"
                )


            # TEST 47

            check(
                count_profiles(context_customer) == 0,
                "Context failure rolls back initialization"
            )


            # TEST 48

            with patch(

                "app.profile_service.get_default_address_row",

                side_effect=sqlite3.OperationalError(
                    "Simulated address query failure"
                )

            ):

                check(
                    expect_error(
                        ProfileDatabaseError,
                        get_customer_profile_with_address,
                        context_customer
                    ),
                    "Address query failure translated"
                )


            # TEST 49

            check(
                count_profiles(context_customer) == 0,
                "Address query failure rolls back initialization"
            )


            # TEST 50

            check(
                expect_error(
                    ProfileResetConfirmationError,
                    reset_customer_profile,
                    customer_one
                ),
                "Unconfirmed reset rejected"
            )


            # TEST 51

            check(
                get_customer_profile(customer_one)
                == baseline,
                "Unconfirmed reset preserves preferences"
            )


            # TEST 52

            check(
                expect_error(
                    InactiveProfileCustomerError,
                    update_customer_profile_partial,
                    inactive_customer,
                    {"preferred_budget": 500}
                ),
                "Inactive customer update rejected"
            )


            # TEST 53

            check(
                count_profiles(inactive_customer) == 0,
                "Inactive customer profile not created"
            )


            # TEST 54
            # Internal helper must respect caller rollback

            conn = get_connection()


            try:

                conn.execute("BEGIN IMMEDIATE")


                write_customer_profile_preferences(
                    conn,
                    customer_one,
                    replacement
                )


                conn.rollback()


            finally:

                conn.close()


            check(
                get_customer_profile(customer_one)
                == baseline,
                "Internal update respects caller rollback"
            )


            # TEST 55

            conn = get_connection()


            try:

                conn.execute("BEGIN IMMEDIATE")


                ensure_customer_profile_row(
                    conn,
                    missing_customer
                )


                conn.rollback()


            finally:

                conn.close()


            check(
                count_profiles(missing_customer) == 0,
                "Internal initialization respects caller rollback"
            )


            # TEST 56
            # Keyboard interruption rollback

            try:

                with database_transaction(write=True) as conn:

                    write_customer_profile_preferences(
                        conn,
                        customer_one,
                        replacement
                    )

                    raise KeyboardInterrupt(
                        "Simulated interruption"
                    )


            except KeyboardInterrupt:

                interrupted = True


            else:

                interrupted = False


            check(
                interrupted,
                "Keyboard interruption propagated"
            )


            # TEST 57

            check(
                get_customer_profile(customer_one)
                == baseline,
                "Interrupted transaction rolled back"
            )


            # TEST 58

            check(
                get_customer_profile(customer_two)
                == second_profile,
                "Other customer unaffected by failures"
            )


            # TEST 59

            check(
                get_addresses(customer_one)
                == addresses_before,
                "Delivery addresses unaffected by failures"
            )


            # TEST 60

            check(
                get_default_address(customer_one)
                == default_before,
                "Default delivery address preserved"
            )


            # TEST 61
            # Verify recovery after failures

            recovered = update_customer_profile_partial(
                customer_one,
                {"preferred_budget": 850}
            )


            check(
                recovered["preferred_budget"] == 850.0,
                "Valid update succeeds after failures"
            )


            # TEST 62

            check(
                recovered["allergens"] == ["peanut"],
                "Recovery preserves saved allergies"
            )


            # TEST 63

            check(
                recovered["diet"] == baseline["diet"]
                and recovered["jain_only"]
                == baseline["jain_only"],
                "Recovery preserves dietary restrictions"
            )


            # TEST 64

            initialized = ensure_customer_profile(
                missing_customer
            )


            check(
                extract_profile_preferences(initialized)
                == get_default_profile_preferences(),
                "Initialization succeeds after failures"
            )


            # TEST 65

            recovered_context = (
                get_customer_profile_with_address(
                    context_customer
                )
            )


            check(
                recovered_context["user_id"]
                == context_customer,
                "Context retrieval succeeds after failures"
            )


            # TEST 66

            check(
                count_profiles() == 4,
                "Expected profile count verified"
            )


            # TEST 67

            check(
                get_customer_profile(customer_two)
                == second_profile,
                "Other customer remains unchanged"
            )


            conn = get_connection()


            try:

                # TEST 68

                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM users"
                    ).fetchone()[0] == 5,
                    "Customer account count unchanged"
                )


                # TEST 69

                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM customer_addresses"
                    ).fetchone()[0] == 1,
                    "Delivery address count unchanged"
                )


                # TEST 70

                check(
                    conn.execute(
                        """
                        SELECT COUNT(*)
                        FROM sqlite_master
                        WHERE type = 'trigger'
                        AND name LIKE 'test_profile_%'
                        """
                    ).fetchone()[0] == 0,
                    "Temporary failure triggers removed"
                )


                # TEST 71

                check(
                    conn.execute(
                        "PRAGMA foreign_keys"
                    ).fetchone()[0] == 1,
                    "Foreign keys enabled"
                )


                # TEST 72

                check(
                    conn.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0] == "ok",
                    "Temporary database integrity verified"
                )


                # TEST 73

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


    # TEST 74

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )


    # TEST 75

    check(
        not temporary_db_path.exists(),
        "Temporary database removed"
    )


    # TEST 76

    check(
        calculate_database_hash(original_db_path)
        == original_hash,
        "Original database unchanged"
    )


    assert passed == 76, (
        f"Unexpected test count: {passed}"
    )


    print("\n" + "=" * 65)

    print(
        f"ALL {passed} PROFILE TRANSACTION "
        f"SAFETY TESTS PASSED"
    )

    print("=" * 65)


if __name__ == "__main__":

    run_tests()