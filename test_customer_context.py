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
    InvalidProfileCustomerError,
    ProfileCustomerNotFoundError,
    InactiveProfileCustomerError,
    ProfileDatabaseError,
    ProfileDataIntegrityError,
    get_customer_profile,
    update_customer_profile,
    update_customer_profile_partial,
    get_customer_profile_with_address,
    extract_profile_preferences,
    resolve_customer_context_city,
    build_customer_context,
    read_customer_context,
    ensure_customer_profile_row,
)

from app.address_service import (
    add_address,
    get_addresses,
    get_default_address,
    set_default_address,
    delete_address,
)

from app.transaction_manager import (
    database_transaction,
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


def create_context_address(
    label,
    city,
    state,
    postal_code,
    latitude,
    longitude
):

    address = create_sample_address()

    address.update({

        "label": label,

        "city": city,

        "state": state,

        "postal_code": postal_code,

        "latitude": latitude,

        "longitude": longitude,

    })

    return address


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


    print("\nCUSTOMER CONTEXT INTEGRATION TESTS")

    print("=" * 65)


    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (
            Path(temporary_directory)
            / "customer_context_test.db"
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


            context = get_customer_profile_with_address(
                customer_one
            )


            # TEST 2

            check(
                context["user_id"] == customer_one,
                "Correct customer context returned"
            )


            # TEST 3

            check(
                count_profiles(customer_one) == 1,
                "Missing profile automatically initialized"
            )


            # TEST 4

            check(
                extract_profile_preferences(
                    context["profile"]
                ) == get_default_profile_preferences(),
                "Default profile preferences returned"
            )


            # TEST 5

            check(
                context["default_address"] is None,
                "Missing default address represented as None"
            )


            # TEST 6

            check(
                context["has_default_address"] is False,
                "Default address availability is false"
            )


            # TEST 7

            check(
                context["effective_city"] == "",
                "Missing effective city represented correctly"
            )


            # TEST 8

            check(
                context["city_source"] == "none",
                "Missing city source represented correctly"
            )


            # TEST 9

            check(
                context["requires_city"] is True,
                "Missing city requires clarification"
            )


            # TEST 10

            check(
                context["requires_address"] is True,
                "Missing address requires clarification"
            )


            # TEST 11

            check(
                context["eta_available"] is False,
                "ETA unavailable without address"
            )


            # TEST 12

            check(
                context["delivery_city_supported"] is False,
                "Missing city not treated as supported"
            )


            # TEST 13

            expected_fields = {

                "user_id",

                "profile",

                "default_address",

                "has_default_address",

                "effective_city",

                "city_source",

                "delivery_city_supported",

                "requires_city",

                "requires_address",

                "eta_available",

            }


            check(
                set(context) == expected_fields,
                "All ten context fields returned"
            )


            # TEST 14

            check(
                get_customer_profile_with_address(
                    customer_one
                ) == context,
                "Repeated context retrieval is idempotent"
            )


            # TEST 15

            preferences = create_sample_preferences()

            preferences["preferred_city"] = "Mumbai"


            saved_profile = update_customer_profile(
                customer_one,
                preferences
            )


            preferred_context = (
                get_customer_profile_with_address(
                    customer_one
                )
            )


            check(
                preferred_context["effective_city"] == "Mumbai",
                "Preferred city used without default address"
            )


            # TEST 16

            check(
                preferred_context["city_source"]
                == "preferred_city",
                "Preferred city source identified"
            )


            # TEST 17

            check(
                preferred_context["delivery_city_supported"]
                is True,
                "Preferred city dataset support recognized"
            )


            # TEST 18

            check(
                preferred_context["requires_city"] is False,
                "Saved preferred city avoids clarification"
            )


            # TEST 19

            check(
                preferred_context["eta_available"] is False,
                "Preferred city alone does not enable ETA"
            )


            # TEST 20

            check(
                preferred_context["profile"] == saved_profile,
                "Saved preferences returned unchanged"
            )


            # TEST 21

            home = add_address(

                customer_one,

                create_context_address(
                    "Home",
                    "Delhi",
                    "Delhi",
                    "110001",
                    28.6139,
                    77.2090
                )

            )


            home_context = (
                get_customer_profile_with_address(
                    customer_one
                )
            )


            check(
                home_context["default_address"]["id"]
                == home["id"],
                "First default delivery address retrieved"
            )


            # TEST 22

            check(
                home_context["has_default_address"] is True,
                "Default address availability recognized"
            )


            # TEST 23

            check(
                home_context["effective_city"] == "Delhi",
                "Default address city takes priority"
            )


            # TEST 24

            check(
                home_context["city_source"] == "default_address",
                "Default address city source identified"
            )


            # TEST 25

            check(
                home_context["profile"]["preferred_city"]
                == "Mumbai",
                "Preferred city remains unchanged"
            )


            # TEST 26

            check(
                home_context["requires_address"] is False,
                "Existing address avoids address clarification"
            )


            # TEST 27

            check(
                home_context["eta_available"] is True,
                "Basic ETA prerequisites available"
            )


            # TEST 28

            check(
                home_context["delivery_city_supported"] is True,
                "Default address city support recognized"
            )


            # TEST 29

            check(
                home_context["default_address"]["latitude"]
                == 28.6139,
                "Default address latitude returned"
            )


            # TEST 30

            check(
                home_context["default_address"]["longitude"]
                == 77.2090,
                "Default address longitude returned"
            )


            # TEST 31

            check(
                home_context["default_address"]
                == get_default_address(customer_one),
                "Integrated address matches address service"
            )


            # TEST 32

            check(
                home_context["profile"]["allergens"]
                == ["peanut"],
                "Saved allergies preserved"
            )


            # TEST 33

            check(
                home_context["profile"]["preferred_budget"]
                == 500.0,
                "Saved budget preserved"
            )


            # TEST 34

            check(
                home_context["profile"]["min_rating"] == 4.5,
                "Saved rating preserved"
            )


            # TEST 35

            check(
                home_context["profile"]["preferred_platform"]
                == "swiggy",
                "Saved platform preserved"
            )


            # TEST 36

            office = add_address(

                customer_one,

                create_context_address(
                    "Office",
                    "Pune",
                    "Maharashtra",
                    "411001",
                    18.5204,
                    73.8567
                )

            )


            check(
                get_customer_profile_with_address(
                    customer_one
                )["default_address"]["id"] == home["id"],
                "Adding another address preserves default"
            )


            # TEST 37

            set_default_address(
                customer_one,
                office["id"]
            )


            office_context = (
                get_customer_profile_with_address(
                    customer_one
                )
            )


            check(
                office_context["default_address"]["id"]
                == office["id"],
                "Changed default address reflected"
            )


            # TEST 38

            check(
                office_context["effective_city"] == "Pune",
                "Effective city follows default address change"
            )


            # TEST 39

            check(
                office_context["profile"] == saved_profile,
                "Address change preserves food preferences"
            )


            # TEST 40

            unsupported = add_address(

                customer_one,

                create_context_address(
                    "Other",
                    "Hapur",
                    "Uttar Pradesh",
                    "245101",
                    28.7306,
                    77.7759
                )

            )


            set_default_address(
                customer_one,
                unsupported["id"]
            )


            unsupported_context = (
                get_customer_profile_with_address(
                    customer_one
                )
            )


            check(
                unsupported_context["effective_city"] == "Hapur",
                "Unsupported address city retained"
            )


            # TEST 41

            check(
                unsupported_context["delivery_city_supported"]
                is False,
                "Unsupported delivery city identified"
            )


            # TEST 42

            check(
                unsupported_context["eta_available"] is False,
                "ETA unavailable for unsupported city"
            )


            # TEST 43

            check(
                unsupported_context["requires_city"] is False,
                "Known unsupported city is not missing city"
            )


            # TEST 44

            check(
                unsupported_context["requires_address"] is False,
                "Unsupported address remains a saved address"
            )


            # TEST 45

            check(
                unsupported_context["profile"]["preferred_city"]
                == "Mumbai",
                "Unsupported address does not overwrite preference"
            )


            # TEST 46

            check(
                unsupported_context["city_source"]
                == "default_address",
                "Unsupported city does not silently fall back"
            )


            # TEST 47

            delete_address(
                customer_one,
                unsupported["id"]
            )


            replacement_context = (
                get_customer_profile_with_address(
                    customer_one
                )
            )


            check(
                replacement_context["default_address"]
                == get_default_address(customer_one),
                "Replacement default address reflected"
            )


            # TEST 48

            check(
                replacement_context["effective_city"]
                in ("Delhi", "Pune"),
                "Replacement address determines effective city"
            )


            # TEST 49

            delete_address(
                customer_one,
                home["id"]
            )

            delete_address(
                customer_one,
                office["id"]
            )


            no_address_context = (
                get_customer_profile_with_address(
                    customer_one
                )
            )


            check(
                no_address_context["default_address"] is None,
                "Deleting all addresses removes default context"
            )


            # TEST 50

            check(
                no_address_context["effective_city"] == "Mumbai",
                "Preferred city restored as fallback"
            )


            # TEST 51

            check(
                no_address_context["eta_available"] is False,
                "ETA unavailable after deleting all addresses"
            )


            # TEST 52

            check(
                no_address_context["profile"] == saved_profile,
                "Address deletion preserves preferences"
            )


            # TEST 53

            second_context = (
                get_customer_profile_with_address(
                    customer_two
                )
            )


            check(
                second_context["user_id"] == customer_two,
                "Second customer context retrieved independently"
            )


            # TEST 54

            check(
                second_context["default_address"] is None,
                "Other customer addresses remain isolated"
            )


            # TEST 55

            check(
                extract_profile_preferences(
                    second_context["profile"]
                ) == get_default_profile_preferences(),
                "Other customer preferences remain isolated"
            )


            # TEST 56

            second_address = add_address(

                customer_two,

                create_context_address(
                    "Home",
                    "Pune",
                    "Maharashtra",
                    "411001",
                    18.5204,
                    73.8567
                )

            )


            check(
                expect_error(
                    ProfileDataIntegrityError,
                    build_customer_context,
                    saved_profile,
                    second_address
                ),
                "Cross-customer address combination rejected"
            )


            # TEST 57

            check(
                get_customer_profile_with_address(
                    customer_one
                )["default_address"] is None,
                "Other customer address never returned"
            )


            # TEST 58

            check(
                get_customer_profile_with_address(
                    customer_two
                )["default_address"]["id"]
                == second_address["id"],
                "Correct second customer address returned"
            )


            # TEST 59

            check(
                get_customer_profile_with_address(
                    customer_one.upper()
                )["user_id"] == customer_one,
                "Uppercase UUID normalized"
            )


            # TEST 60

            check(
                get_customer_profile_with_address(
                    f"  {customer_one}  "
                )["user_id"] == customer_one,
                "UUID whitespace normalized"
            )


            # TEST 61

            check(
                expect_error(
                    InvalidProfileCustomerError,
                    get_customer_profile_with_address,
                    "invalid-id"
                ),
                "Invalid customer identity rejected"
            )


            # TEST 62

            check(
                expect_error(
                    InvalidProfileCustomerError,
                    get_customer_profile_with_address,
                    None
                ),
                "Missing customer identity rejected"
            )


            # TEST 63

            check(
                expect_error(
                    ProfileCustomerNotFoundError,
                    get_customer_profile_with_address,
                    unknown_customer
                ),
                "Unknown customer rejected"
            )


            # TEST 64

            check(
                count_profiles(unknown_customer) == 0,
                "Unknown customer profile not created"
            )


            # TEST 65

            check(
                expect_error(
                    InactiveProfileCustomerError,
                    get_customer_profile_with_address,
                    inactive_customer
                ),
                "Inactive customer rejected"
            )


            # TEST 66

            check(
                count_profiles(inactive_customer) == 0,
                "Inactive customer profile not created"
            )


            # TEST 67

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
                    get_customer_profile_with_address,
                    customer_one
                ),
                "Inactive existing customer context rejected"
            )


            # TEST 68

            execute_sql(
                """
                UPDATE users
                SET is_active = 1
                WHERE id = ?
                """,
                (customer_one,)
            )


            check(
                get_customer_profile_with_address(
                    customer_one
                )["profile"] == saved_profile,
                "Reactivated customer preferences preserved"
            )


            # TEST 69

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
                    get_customer_profile_with_address,
                    customer_one
                ),
                "Corrupted customer profile rejected"
            )


            # TEST 70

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
                "Corrupted allergies not silently cleared"
            )


            # TEST 71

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
                get_customer_profile_with_address(
                    customer_one
                )["profile"] == saved_profile,
                "Repaired profile retrieved successfully"
            )


            # TEST 72

            with patch(
                "app.profile_service.database_transaction",
                wraps=database_transaction
            ) as transaction_mock:

                get_customer_profile_with_address(
                    customer_one
                )

                transaction_mock.assert_called_once_with(
                    write=False
                )


                check(
                    True,
                    "Existing context uses one read transaction"
                )


            # TEST 73

            with patch(
                "app.transaction_manager.get_connection",
                side_effect=sqlite3.OperationalError(
                    "Simulated connection failure"
                )
            ):

                check(
                    expect_error(
                        ProfileDatabaseError,
                        get_customer_profile_with_address,
                        customer_one
                    ),
                    "Connection failure translated correctly"
                )


            # TEST 74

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
                        customer_one
                    ),
                    "Address query failure translated correctly"
                )


            # TEST 75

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
                        rollback_customer
                    ),
                    "Context creation failure propagated"
                )


            # TEST 76

            check(
                count_profiles(rollback_customer) == 0,
                "Failed context initialization rolled back"
            )


            # TEST 77

            recovered = get_customer_profile_with_address(
                rollback_customer
            )


            check(
                recovered["user_id"] == rollback_customer,
                "Context retrieval succeeds after rollback"
            )


            # TEST 78

            check(
                count_profiles(rollback_customer) == 1,
                "Recovered profile initialized exactly once"
            )


            # TEST 79

            with ThreadPoolExecutor(
                max_workers=8
            ) as executor:

                results = list(
                    executor.map(
                        get_customer_profile_with_address,
                        [concurrent_customer] * 8
                    )
                )


            check(
                len(results) == 8,
                "Eight concurrent context requests completed"
            )


            # TEST 80

            check(
                all(
                    result == results[0]
                    for result in results
                ),
                "Concurrent contexts are identical"
            )


            # TEST 81

            check(
                count_profiles(concurrent_customer) == 1,
                "Concurrent context creates no duplicate profile"
            )


            # TEST 82

            context_before = (
                get_customer_profile_with_address(
                    customer_one
                )
            )


            update_customer_profile_partial(
                customer_one,
                {"preferred_budget": 900}
            )


            context_after = (
                get_customer_profile_with_address(
                    customer_one
                )
            )


            check(
                context_after["profile"]["preferred_budget"]
                == 900.0,
                "Updated preferences reflected in context"
            )


            # TEST 83

            check(
                context_after["effective_city"]
                == context_before["effective_city"],
                "Budget update preserves effective city"
            )


            # TEST 84

            check(
                context_after["profile"]["allergens"]
                == ["peanut"],
                "Context update preserves allergies"
            )


            # TEST 85

            context_after["profile"]["allergens"].clear()


            check(
                get_customer_profile_with_address(
                    customer_one
                )["profile"]["allergens"] == ["peanut"],
                "Returned context mutation does not affect database"
            )


            # TEST 86

            check(
                count_profiles() == 4,
                "Expected profile count verified"
            )


            conn = get_connection()


            try:

                # TEST 87

                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM users"
                    ).fetchone()[0] == 5,
                    "Customer account count verified"
                )


                # TEST 88

                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM customer_addresses"
                    ).fetchone()[0] == 1,
                    "Expected address count verified"
                )


                # TEST 89

                check(
                    conn.execute(
                        "PRAGMA foreign_keys"
                    ).fetchone()[0] == 1,
                    "Foreign keys enabled"
                )


                # TEST 90

                check(
                    conn.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0] == "ok",
                    "Temporary database integrity verified"
                )


                # TEST 91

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


    # TEST 92

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )


    # TEST 93

    check(
        not temporary_db_path.exists(),
        "Temporary database removed"
    )


    # TEST 94

    check(
        calculate_database_hash(original_db_path)
        == original_hash,
        "Original database unchanged"
    )


    assert passed == 94, (
        f"Unexpected test count: {passed}"
    )


    print("\n" + "=" * 65)

    print(
        f"ALL {passed} CUSTOMER CONTEXT "
        f"INTEGRATION TESTS PASSED"
    )

    print("=" * 65)


if __name__ == "__main__":

    run_tests()