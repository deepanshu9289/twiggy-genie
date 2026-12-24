from pathlib import Path
from tempfile import TemporaryDirectory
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
    ProfileResetConfirmationError,
    InactiveProfileCustomerError,
    ProfileCustomerNotFoundError,
    ensure_customer_profile,
    get_customer_profile,
    update_customer_profile,
    update_customer_profile_partial,
    reset_customer_profile,
    get_customer_profile_with_address,
    extract_profile_preferences,
)

from app.address_service import (
    add_address,
    get_addresses,
    get_default_address,
    get_address_by_id,
    set_default_address,
    update_address,
    delete_address,
    AddressNotFoundError,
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

        print(f"PASS {passed}: {description}")


    print("\nCUSTOMER PROFILE LIFECYCLE TESTS")
    print("=" * 65)

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )

    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (
            Path(temporary_directory)
            / "profile_lifecycle_test.db"
        )

        try:

            database.DB_PATH = temporary_db_path

            create_users_table()
            create_customer_profile_tables()

            customer_one = str(uuid4())
            customer_two = str(uuid4())
            unknown_customer = str(uuid4())

            conn = get_connection()

            try:

                create_test_customer(
                    conn,
                    customer_one
                )

                create_test_customer(
                    conn,
                    customer_two
                )

                conn.commit()

            finally:

                conn.close()

            account_before = get_account_snapshot(
                customer_one
            )

            # PROFILE INITIALIZATION

            original_profile = ensure_customer_profile(
                customer_one
            )

            check(
                extract_profile_preferences(
                    original_profile
                ) == get_default_profile_preferences(),
                "Default profile initialized"
            )

            check(
                ensure_customer_profile(
                    customer_one
                ) == original_profile,
                "Profile initialization is idempotent"
            )

            check(
                count_profiles(customer_one) == 1,
                "Exactly one customer profile exists"
            )

            context = get_customer_profile_with_address(
                customer_one
            )

            check(
                context["default_address"] is None
                and context["requires_city"] is True
                and context["requires_address"] is True
                and context["eta_available"] is False,
                "New customer context verified"
            )

            second_profile = get_customer_profile(
                customer_two
            )

            check(
                second_profile["user_id"] == customer_two,
                "Second customer initialized independently"
            )

            # COMPLETE PROFILE UPDATE

            preferences = create_sample_preferences()

            updated_profile = update_customer_profile(
                customer_one,
                preferences
            )

            check(
                extract_profile_preferences(
                    updated_profile
                ) == preferences,
                "All profile preferences saved"
            )

            check(
                updated_profile["created_at"]
                == original_profile["created_at"],
                "Original creation timestamp preserved"
            )

            context = get_customer_profile_with_address(
                customer_one
            )

            check(
                context["effective_city"]
                == preferences["preferred_city"]
                and context["city_source"]
                == "preferred_city",
                "Preferred city used without default address"
            )

            # PARTIAL PROFILE UPDATE

            partial_profile = update_customer_profile_partial(
                customer_one,
                {
                    "preferred_budget": 750
                }
            )

            check(
                partial_profile["preferred_budget"] == 750.0,
                "Partial budget update saved"
            )

            expected_preferences = dict(preferences)

            expected_preferences["preferred_budget"] = 750.0

            check(
                extract_profile_preferences(
                    partial_profile
                ) == expected_preferences,
                "Unsubmitted preferences preserved"
            )

            check(
                get_customer_profile(customer_two)
                == second_profile,
                "Other customer profile unchanged"
            )

            # PROTECTED PROFILE FIELDS

            check(
                expect_error(
                    ValueError,
                    update_customer_profile_partial,
                    customer_one,
                    {
                        "user_id": customer_two
                    }
                ),
                "Protected customer identity rejected"
            )

            check(
                get_customer_profile(customer_one)
                == partial_profile,
                "Invalid update preserves profile"
            )

            # ADDRESS LIFECYCLE

            home_input = create_sample_address()

            home_input.update(
                {
                    "label": "Home",
                    "city": "Delhi",
                    "state": "Delhi",
                    "postal_code": "110001",
                    "latitude": 28.6139,
                    "longitude": 77.2090,
                }
            )

            home = add_address(
                customer_one,
                home_input
            )

            check(
                home["user_id"] == customer_one,
                "Home address belongs to correct customer"
            )

            set_default_address(
                customer_one,
                home["id"]
            )

            context = get_customer_profile_with_address(
                customer_one
            )

            check(
                context["default_address"]["id"]
                == home["id"],
                "Default address included in context"
            )

            check(
                context["effective_city"] == "Delhi"
                and context["city_source"]
                == "default_address",
                "Default address takes priority over preferred city"
            )

            check(
                context["eta_available"] is True,
                "Supported delivery location enables ETA context"
            )

            # SECOND DELIVERY ADDRESS

            office_input = create_sample_address()

            office_input.update(
                {
                    "label": "Office",
                    "city": "Mumbai",
                    "state": "Maharashtra",
                    "postal_code": "400001",
                    "latitude": 19.0760,
                    "longitude": 72.8777,
                }
            )

            office = add_address(
                customer_one,
                office_input
            )

            check(
                get_addresses(customer_one)[
                    "total_addresses"
                ] == 2,
                "Two customer addresses saved"
            )

            set_default_address(
                customer_one,
                office["id"]
            )

            context = get_customer_profile_with_address(
                customer_one
            )

            check(
                context["default_address"]["id"]
                == office["id"],
                "Default address successfully switched"
            )

            check(
                context["effective_city"] == "Mumbai",
                "Effective city updated after default switch"
            )

            check(
                get_customer_profile(customer_one)
                == partial_profile,
                "Address changes preserve profile preferences"
            )

            # CROSS-CUSTOMER PROTECTION

            check(
                expect_error(
                    AddressNotFoundError,
                    get_address_by_id,
                    customer_two,
                    office["id"]
                ),
                "Cross-customer address access rejected"
            )

            check(
                get_addresses(customer_two)[
                    "total_addresses"
                ] == 0,
                "Customer addresses remain isolated"
            )

            # ADDRESS UPDATE

            updated_office = update_address(
                customer_one,
                office["id"],
                {
                    "city": "Delhi",
                    "state": "Delhi",
                    "postal_code": "110001",
                    "latitude": 28.6139,
                    "longitude": 77.2090,
                }
            )

            check(
                updated_office["id"] == office["id"]
                and updated_office["is_default"] is True,
                "Address update preserves identity and default status"
            )

            check(
                get_customer_profile_with_address(
                    customer_one
                )["effective_city"] == "Delhi",
                "Customer context reflects updated address"
            )

            # PROFILE RESET PROTECTION

            addresses_before = get_addresses(
                customer_one
            )

            default_before = get_default_address(
                customer_one
            )

            check(
                expect_error(
                    ProfileResetConfirmationError,
                    reset_customer_profile,
                    customer_one
                ),
                "Unconfirmed profile reset rejected"
            )

            check(
                get_customer_profile(customer_one)
                == partial_profile,
                "Unconfirmed reset preserves existing preferences"
            )

            # CONFIRMED PROFILE RESET

            reset_profile = reset_customer_profile(
                customer_one,
                True
            )

            check(
                extract_profile_preferences(
                    reset_profile
                ) == get_default_profile_preferences(),
                "Confirmed reset restores all defaults"
            )

            check(
                reset_profile["user_id"] == customer_one
                and reset_profile["created_at"]
                == original_profile["created_at"],
                "Reset preserves profile identity and creation date"
            )

            check(
                get_addresses(customer_one)
                == addresses_before,
                "Profile reset preserves all saved addresses"
            )

            check(
                get_default_address(customer_one)
                == default_before,
                "Profile reset preserves default address"
            )

            check(
                get_account_snapshot(customer_one)
                == account_before,
                "Profile operations preserve account information"
            )

            context = get_customer_profile_with_address(
                customer_one
            )

            check(
                context["effective_city"] == "Delhi"
                and context["city_source"]
                == "default_address",
                "Delivery context remains valid after reset"
            )

            # ADDRESS DELETION

            delete_address(
                customer_one,
                home["id"]
            )

            delete_address(
                customer_one,
                office["id"]
            )

            check(
                get_addresses(customer_one)[
                    "total_addresses"
                ] == 0,
                "Both customer addresses deleted"
            )

            context = get_customer_profile_with_address(
                customer_one
            )

            check(
                context["default_address"] is None
                and context["requires_city"] is True
                and context["requires_address"] is True
                and context["eta_available"] is False,
                "Context correctly handles removal of all addresses"
            )

            check(
                extract_profile_preferences(
                    context["profile"]
                ) == get_default_profile_preferences(),
                "Address deletion preserves reset preferences"
            )

            # ACCOUNT DEACTIVATION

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
                "Inactive customer profile access rejected"
            )

            check(
                expect_error(
                    InactiveProfileCustomerError,
                    update_customer_profile_partial,
                    customer_one,
                    {
                        "preferred_budget": 500
                    }
                ),
                "Inactive customer profile modification rejected"
            )

            check(
                expect_error(
                    InactiveProfileCustomerError,
                    get_customer_profile_with_address,
                    customer_one
                ),
                "Inactive customer context access rejected"
            )

            # ACCOUNT REACTIVATION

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
                == reset_profile,
                "Reactivated customer profile preserved"
            )

            # UNKNOWN CUSTOMER PROTECTION

            check(
                expect_error(
                    ProfileCustomerNotFoundError,
                    get_customer_profile,
                    unknown_customer
                ),
                "Unknown customer rejected"
            )

            check(
                count_profiles(unknown_customer) == 0,
                "Unknown customer creates no profile"
            )

            # FINAL CUSTOMER ISOLATION

            check(
                get_customer_profile(customer_two)
                == second_profile,
                "Second customer remains unaffected"
            )

            check(
                count_profiles() == 2,
                "No duplicate or unauthorized profiles created"
            )

            # DATABASE INTEGRITY

            conn = get_connection()

            try:

                check(
                    conn.execute(
                        "PRAGMA foreign_keys"
                    ).fetchone()[0] == 1,
                    "Foreign key enforcement enabled"
                )

                check(
                    conn.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0] == "ok",
                    "Database integrity verified"
                )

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

    # PRODUCTION DATABASE PROTECTION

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
        "Original database remains unchanged"
    )

    assert passed == 50

    print("=" * 65)

    print(
        f"ALL {passed} PROFILE LIFECYCLE TESTS PASSED"
    )

    print("=" * 65)


if __name__ == "__main__":

    run_tests()