import sqlite3
import hashlib

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from unittest.mock import patch

import app.database as database

from app.database import (
    get_connection,
    create_users_table,
    create_customer_profile_tables
)

from app.address_service import (
    add_address,
    get_addresses,
    get_default_address,
    get_address_by_id,
    set_default_address,
    update_address,
    ensure_default_address,
    repair_missing_default_addresses,
    AddressDatabaseError
)

from test_add_address import (
    create_test_customer,
    count_customer_addresses,
    expect_error
)

from test_automatic_default_address import (
    count_default_addresses,
    create_address_input
)

from test_default_address_replacement import (
    set_test_creation_time
)


# Calculate database fingerprint

def calculate_database_hash(file_path):

    return hashlib.sha256(
        Path(file_path).read_bytes()
    ).hexdigest()


# Remove default flags for testing

def remove_test_default(user_id):

    conn = get_connection()

    try:

        conn.execute(
            """
            UPDATE customer_addresses
            SET is_default = 0
            WHERE user_id = ?
            """,
            (user_id,)
        )

        conn.commit()

    finally:

        conn.close()


# Change customer account status for testing

def set_test_customer_status(user_id, status):

    conn = get_connection()

    try:

        conn.execute(
            """
            UPDATE users
            SET is_active = ?
            WHERE id = ?
            """,
            (
                status,
                user_id
            )
        )

        conn.commit()

    finally:

        conn.close()


# Run repair tests

def run_repair_tests():

    passed = 0


    # Generate temporary customer identifiers

    user1 = str(uuid4())
    user2 = str(uuid4())
    user3 = str(uuid4())
    user4 = str(uuid4())
    user5 = str(uuid4())
    empty_user = str(uuid4())
    inactive_user = str(uuid4())


    # Create temporary customers

    for user_id in [
        user1,
        user2,
        user3,
        user4,
        user5,
        empty_user,
        inactive_user
    ]:

        create_test_customer(user_id)


    # Test 1: Empty database repair

    result = repair_missing_default_addresses()

    assert result["customers_checked"] == 0

    assert result["customers_repaired"] == 0

    passed += 1
    print("PASS 1: Empty address database handled")


    # Create customer addresses

    home = add_address(
        user1,
        create_address_input("Home")
    )

    office = add_address(
        user1,
        create_address_input("Office")
    )

    college = add_address(
        user1,
        create_address_input("College")
    )

    single = add_address(
        user2,
        create_address_input("Home")
    )

    preserved_home = add_address(
        user3,
        create_address_input("Home")
    )

    preserved_office = add_address(
        user3,
        create_address_input("Office")
    )

    inactive_home = add_address(
        inactive_user,
        create_address_input("Home")
    )


    # Assign deterministic timestamps

    set_test_creation_time(
        home["id"],
        "2020-01-01 00:00:00"
    )

    set_test_creation_time(
        office["id"],
        "2020-01-02 00:00:00"
    )

    set_test_creation_time(
        college["id"],
        "2020-01-03 00:00:00"
    )


    # Select a non-oldest existing default

    preserved_default = set_default_address(
        user3,
        preserved_office["id"]
    )


    # Test 2: Healthy database requires no repair

    result = repair_missing_default_addresses()

    assert result["customers_repaired"] == 0

    passed += 1
    print("PASS 2: Healthy database unchanged")


    # Prepare missing default fixtures

    remove_test_default(user1)

    remove_test_default(user2)

    remove_test_default(inactive_user)

    set_test_customer_status(
        inactive_user,
        0
    )


    # Test 3: Missing default fixtures verified

    assert get_default_address(user1) is None

    assert get_default_address(user2) is None

    passed += 1
    print("PASS 3: Missing default fixtures verified")


    # Execute repair

    result = repair_missing_default_addresses()


    # Test 4: Correct customers checked

    assert result["customers_checked"] == 2

    passed += 1
    print("PASS 4: Correct customers checked")


    # Test 5: Correct customers repaired

    assert result["customers_repaired"] == 2

    passed += 1
    print("PASS 5: Correct customers repaired")


    # Test 6: Oldest address selected

    assert get_default_address(
        user1
    )["id"] == home["id"]

    passed += 1
    print("PASS 6: Oldest address selected")


    # Test 7: Single address repaired

    assert get_default_address(
        user2
    )["id"] == single["id"]

    passed += 1
    print("PASS 7: Single address repaired")


    # Test 8: Existing default preserved

    assert get_default_address(
        user3
    ) == preserved_default

    passed += 1
    print("PASS 8: Existing default preserved")


    # Test 9: Exactly one default per customer

    for user_id in [
        user1,
        user2,
        user3
    ]:

        assert count_default_addresses(
            user_id
        ) == 1

    passed += 1
    print("PASS 9: Default uniqueness verified")


    # Test 10: Inactive customer skipped

    assert result[
        "inactive_customers_skipped"
    ] == 1

    assert count_default_addresses(
        inactive_user
    ) == 0

    passed += 1
    print("PASS 10: Inactive customer skipped")


    # Test 11: Empty customer unaffected

    assert get_default_address(
        empty_user
    ) is None

    assert count_customer_addresses(
        empty_user
    ) == 0

    passed += 1
    print("PASS 11: Empty customer unaffected")


    # Test 12: All saved addresses preserved

    assert count_customer_addresses(user1) == 3

    assert count_customer_addresses(user2) == 1

    assert count_customer_addresses(user3) == 2

    passed += 1
    print("PASS 12: Saved addresses preserved")


    # Test 13: No remaining active missing defaults

    assert result[
        "remaining_missing_defaults"
    ] == 0

    passed += 1
    print("PASS 13: No active missing defaults remain")


    # Test 14: Repair response structure

    assert set(result.keys()) == {
        "message",
        "customers_checked",
        "customers_repaired",
        "inactive_customers_skipped",
        "remaining_missing_defaults"
    }

    passed += 1
    print("PASS 14: Repair response structure verified")


    # Test 15: Repeated repair is idempotent

    before = get_addresses(user1)

    result = repair_missing_default_addresses()

    assert result["customers_repaired"] == 0

    assert get_addresses(user1) == before

    passed += 1
    print("PASS 15: Repeated repair is idempotent")


    # Test 16: Reactivated customer repaired

    set_test_customer_status(
        inactive_user,
        1
    )

    result = repair_missing_default_addresses()

    assert result["customers_repaired"] == 1

    assert get_default_address(
        inactive_user
    )["id"] == inactive_home["id"]

    passed += 1
    print("PASS 16: Reactivated customer repaired")


    # Test 17: Timestamp tie-breaker

    first = add_address(
        user4,
        create_address_input("Home")
    )

    second = add_address(
        user4,
        create_address_input("Office")
    )

    for address in [
        first,
        second
    ]:

        set_test_creation_time(
            address["id"],
            "2020-01-01 00:00:00"
        )

    remove_test_default(user4)

    repair_missing_default_addresses()

    expected_id = min(
        first["id"],
        second["id"]
    )

    assert get_default_address(
        user4
    )["id"] == expected_id

    passed += 1
    print("PASS 17: Timestamp tie-breaker verified")


    # Test 18: Unsupported city repaired

    unsupported = add_address(
        user5,
        create_address_input("Home")
    )

    update_address(
        user5,
        unsupported["id"],
        {
            "city": "Hapur",
            "state": "Uttar Pradesh",
            "postal_code": "245101",
            "latitude": 28.7306,
            "longitude": 77.7759
        }
    )

    remove_test_default(user5)

    repair_missing_default_addresses()

    result = get_default_address(user5)

    assert result["is_default"] is True

    assert result[
        "delivery_support"
    ]["supported"] is False

    passed += 1
    print("PASS 18: Unsupported city repaired")


    # Test 19: Address information preserved

    before = get_address_by_id(
        user1,
        home["id"]
    )

    remove_test_default(user1)

    repair_missing_default_addresses()

    after = get_address_by_id(
        user1,
        home["id"]
    )

    for field in before:

        if field not in {
            "is_default",
            "updated_at"
        }:

            assert before[field] == after[field]

    passed += 1
    print("PASS 19: Address information preserved")


    # Prepare rollback fixtures

    remove_test_default(user1)

    remove_test_default(user2)

    before_user1 = get_addresses(user1)

    before_user2 = get_addresses(user2)


    # Test 20: Runtime failure rollback

    with patch(
        "app.address_service.ensure_default_address",
        side_effect=RuntimeError(
            "Simulated repair failure"
        )
    ):

        assert expect_error(
            RuntimeError,
            repair_missing_default_addresses
        )

    assert get_addresses(user1) == before_user1

    assert get_addresses(user2) == before_user2

    passed += 1
    print("PASS 20: Runtime failure rolled back")


    # Test 21: SQLite failure rollback

    with patch(
        "app.address_service.ensure_default_address",
        side_effect=sqlite3.OperationalError(
            "Simulated SQLite failure"
        )
    ):

        assert expect_error(
            AddressDatabaseError,
            repair_missing_default_addresses
        )

    assert get_addresses(user1) == before_user1

    assert get_addresses(user2) == before_user2

    passed += 1
    print("PASS 21: SQLite failure rolled back")


    # Test 22: Partial repair rollback

    repair_calls = []


    def fail_on_second_customer(conn, user_id):

        repair_calls.append(user_id)

        if len(repair_calls) == 2:

            raise RuntimeError(
                "Simulated second customer failure"
            )

        return ensure_default_address(
            conn,
            user_id
        )


    with patch(
        "app.address_service.ensure_default_address",
        side_effect=fail_on_second_customer
    ):

        assert expect_error(
            RuntimeError,
            repair_missing_default_addresses
        )

    assert len(repair_calls) == 2

    assert get_addresses(user1) == before_user1

    assert get_addresses(user2) == before_user2

    passed += 1
    print("PASS 22: Partial repair fully rolled back")


    # Test 23: Invalid repair result rejected

    with patch(
        "app.address_service.ensure_default_address",
        return_value=None
    ):

        assert expect_error(
            AddressDatabaseError,
            repair_missing_default_addresses
        )

    assert get_addresses(user1) == before_user1

    assert get_addresses(user2) == before_user2

    passed += 1
    print("PASS 23: Invalid repair result rejected")


    # Test 24: Connection-opening failure handled

    with patch(
        "app.address_service.get_connection",
        side_effect=sqlite3.OperationalError(
            "Simulated connection failure"
        )
    ):

        assert expect_error(
            AddressDatabaseError,
            repair_missing_default_addresses
        )

    passed += 1
    print("PASS 24: Connection failure handled")


    # Test 25: Successful repair after failures

    result = repair_missing_default_addresses()

    assert result["customers_repaired"] == 2

    assert count_default_addresses(user1) == 1

    assert count_default_addresses(user2) == 1

    passed += 1
    print("PASS 25: Repair successful after failures")


    # Test 26: Global default constraints

    conn = get_connection()

    try:

        duplicates = conn.execute(
            """
            SELECT user_id
            FROM customer_addresses
            WHERE is_default = 1
            GROUP BY user_id
            HAVING COUNT(*) > 1
            """
        ).fetchall()

        missing = conn.execute(
            """
            SELECT user_id
            FROM customer_addresses
            GROUP BY user_id
            HAVING SUM(is_default) = 0
            """
        ).fetchall()

        assert duplicates == []

        assert missing == []

    finally:

        conn.close()

    passed += 1
    print("PASS 26: Global default constraints verified")


    # Test 27: Database integrity

    conn = get_connection()

    try:

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

        assert conn.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0] == 1

    finally:

        conn.close()

    passed += 1
    print("PASS 27: Database integrity verified")


    # Test 28: Final repair requires no changes

    result = repair_missing_default_addresses()

    assert result["customers_checked"] == 0

    assert result["customers_repaired"] == 0

    assert result["inactive_customers_skipped"] == 0

    assert result["remaining_missing_defaults"] == 0

    passed += 1
    print("PASS 28: Final repair requires no changes")


    assert passed == 28

    return passed


# Execute tests inside isolated temporary database

def run_tests():

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory(
        prefix="twiggy_default_repair_"
    ) as temp_directory:

        temporary_db_path = (
            Path(temp_directory)
            / "default_repair.db"
        )


        with patch.object(
            database,
            "DB_PATH",
            temporary_db_path
        ):

            create_users_table()

            create_customer_profile_tables()

            passed = run_repair_tests()


    # Test 29: Temporary database cleanup

    assert database.DB_PATH == original_db_path

    assert not temporary_db_path.exists()

    assert not Path(temp_directory).exists()

    passed += 1
    print("PASS 29: Temporary database cleaned")


    # Test 30: Original database unchanged

    assert calculate_database_hash(
        original_db_path
    ) == original_hash

    passed += 1
    print("PASS 30: Original database unchanged")


    assert passed == 30

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} DEFAULT ADDRESS REPAIR TESTS PASSED"
    )

    print("=" * 60)


# Execute tests directly

if __name__ == "__main__":

    run_tests()