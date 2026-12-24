import sqlite3
import hashlib

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

import app.database as database

from app.database import (
    get_connection,
    create_users_table,
    create_customer_profile_tables
)

from app.address_service import (
    add_address,
    get_addresses,
    get_address_by_id,
    get_default_address,
    set_default_address,
    update_address,
    delete_address,
    ensure_default_address,
    CustomerNotFoundError,
    InactiveCustomerError,
    AddressNotFoundError,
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


# Calculate database fingerprint

def calculate_database_hash(file_path):

    return hashlib.sha256(
        Path(file_path).read_bytes()
    ).hexdigest()


# Set creation timestamp for deterministic testing

def set_test_creation_time(address_id, timestamp):

    conn = get_connection()

    try:

        conn.execute(
            """
            UPDATE customer_addresses
            SET created_at = ?
            WHERE id = ?
            """,
            (
                timestamp,
                address_id
            )
        )

        conn.commit()

    finally:

        conn.close()


# Run default address replacement tests

def run_replacement_tests():

    passed = 0


    # Generate temporary customer identifiers

    user1 = str(uuid4())
    user2 = str(uuid4())
    user3 = str(uuid4())
    empty_user = str(uuid4())
    inactive_user = str(uuid4())
    unknown_user = str(uuid4())
    unknown_address = str(uuid4())


    # Create temporary customers

    create_test_customer(user1)
    create_test_customer(user2)
    create_test_customer(user3)
    create_test_customer(empty_user)
    create_test_customer(inactive_user)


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

    gym = add_address(
        user1,
        create_address_input("Gym")
    )

    other = add_address(
        user2,
        create_address_input("Home")
    )

    inactive_home = add_address(
        inactive_user,
        create_address_input("Home")
    )


    # Assign deterministic creation timestamps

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

    set_test_creation_time(
        gym["id"],
        "2020-01-04 00:00:00"
    )


    # Deactivate temporary customer

    conn = get_connection()

    try:

        conn.execute(
            """
            UPDATE users
            SET is_active = 0
            WHERE id = ?
            """,
            (inactive_user,)
        )

        conn.commit()

    finally:

        conn.close()


    # Test 1: Initial default verified

    assert get_default_address(
        user1
    )["id"] == home["id"]

    passed += 1
    print("PASS 1: Initial default verified")


    # Test 2: Delete non-default address

    result = delete_address(
        user1,
        gym["id"]
    )

    assert result["deleted"] is True

    assert result["was_default"] is False

    passed += 1
    print("PASS 2: Non-default address deleted")


    # Test 3: Existing default preserved

    assert get_default_address(
        user1
    )["id"] == home["id"]

    passed += 1
    print("PASS 3: Existing default preserved")


    # Test 4: Remaining address count

    assert result["remaining_addresses"] == 3

    assert count_customer_addresses(user1) == 3

    passed += 1
    print("PASS 4: Remaining address count verified")


    # Test 5: Delete current default address

    result = delete_address(
        user1,
        home["id"]
    )

    assert result["deleted"] is True

    assert result["was_default"] is True

    passed += 1
    print("PASS 5: Current default deleted")


    # Test 6: Oldest remaining address selected

    replacement = get_default_address(user1)

    assert replacement["id"] == office["id"]

    passed += 1
    print("PASS 6: Oldest remaining address selected")


    # Test 7: Replacement default flag

    assert replacement["is_default"] is True

    passed += 1
    print("PASS 7: Replacement default flag verified")


    # Test 8: Exactly one default remains

    assert count_default_addresses(user1) == 1

    passed += 1
    print("PASS 8: Exactly one default remains")


    # Test 9: Other remaining address non-default

    assert get_address_by_id(
        user1,
        college["id"]
    )["is_default"] is False

    passed += 1
    print("PASS 9: Other address remains non-default")


    # Test 10: Replacement appears first

    assert get_addresses(
        user1
    )["addresses"][0]["id"] == office["id"]

    passed += 1
    print("PASS 10: Replacement appears first")


    # Test 11: Deleted address unavailable

    assert expect_error(
        AddressNotFoundError,
        get_address_by_id,
        user1,
        home["id"]
    )

    passed += 1
    print("PASS 11: Deleted address unavailable")


    # Test 12: Other customer unaffected

    assert get_default_address(user2) == other

    passed += 1
    print("PASS 12: Other customer unaffected")


    # Test 13: Delete replacement default

    result = delete_address(
        user1,
        office["id"]
    )

    assert result["was_default"] is True

    assert result["remaining_addresses"] == 1

    passed += 1
    print("PASS 13: Replacement default deleted")


    # Test 14: Last remaining address becomes default

    assert get_default_address(
        user1
    )["id"] == college["id"]

    passed += 1
    print("PASS 14: Last remaining address becomes default")


    # Test 15: Delete final remaining address

    result = delete_address(
        user1,
        college["id"]
    )

    assert result["deleted"] is True

    assert result["remaining_addresses"] == 0

    passed += 1
    print("PASS 15: Final remaining address deleted")


    # Test 16: No default remains

    assert get_default_address(user1) is None

    assert count_default_addresses(user1) == 0

    passed += 1
    print("PASS 16: No default remains")


    # Test 17: Empty address list

    result = get_addresses(user1)

    assert result["total_addresses"] == 0

    assert result["addresses"] == []

    passed += 1
    print("PASS 17: Empty address list verified")


    # Test 18: New address becomes default again

    new_home = add_address(
        user1,
        create_address_input("Home")
    )

    assert new_home["is_default"] is True

    passed += 1
    print("PASS 18: New address becomes default again")


    # Test 19: Repeated deletion rejected

    assert expect_error(
        AddressNotFoundError,
        delete_address,
        user1,
        home["id"]
    )

    passed += 1
    print("PASS 19: Repeated deletion rejected")


    # Test 20: Nonexistent address rejected

    assert expect_error(
        AddressNotFoundError,
        delete_address,
        user1,
        unknown_address
    )

    passed += 1
    print("PASS 20: Nonexistent address rejected")


    # Test 21: Cross-customer deletion rejected

    assert expect_error(
        AddressNotFoundError,
        delete_address,
        user1,
        other["id"]
    )

    assert get_default_address(user2) == other

    passed += 1
    print("PASS 21: Cross-customer deletion rejected")


    # Test 22: Reverse ownership violation rejected

    assert expect_error(
        AddressNotFoundError,
        delete_address,
        user2,
        new_home["id"]
    )

    passed += 1
    print("PASS 22: Reverse ownership violation rejected")


    # Test 23: Unknown customer rejected

    assert expect_error(
        CustomerNotFoundError,
        delete_address,
        unknown_user,
        new_home["id"]
    )

    passed += 1
    print("PASS 23: Unknown customer rejected")


    # Test 24: Inactive customer rejected

    assert expect_error(
        InactiveCustomerError,
        delete_address,
        inactive_user,
        inactive_home["id"]
    )

    passed += 1
    print("PASS 24: Inactive customer rejected")


    # Test 25: Invalid identifiers rejected

    for invalid_id in [
        None,
        True,
        False,
        123,
        "",
        [],
        {},
        "invalid-uuid",
        "' OR 1=1 --"
    ]:

        assert expect_error(
            ValueError,
            delete_address,
            user1,
            invalid_id
        )

        assert expect_error(
            ValueError,
            delete_address,
            invalid_id,
            new_home["id"]
        )

    passed += 1
    print("PASS 25: Invalid identifiers rejected")


    # Create additional addresses for rollback tests

    new_office = add_address(
        user1,
        create_address_input("Office")
    )

    new_college = add_address(
        user1,
        create_address_input("College")
    )


    # Test 26: Runtime failure rollback

    before = get_addresses(user1)

    with patch(
        "app.address_service.ensure_default_address",
        side_effect=RuntimeError(
            "Simulated replacement failure"
        )
    ):

        assert expect_error(
            RuntimeError,
            delete_address,
            user1,
            new_home["id"]
        )

    assert get_addresses(user1) == before

    passed += 1
    print("PASS 26: Runtime failure rolled back")


    # Test 27: SQLite failure rollback

    before = get_addresses(user1)

    with patch(
        "app.address_service.ensure_default_address",
        side_effect=sqlite3.OperationalError(
            "Simulated database failure"
        )
    ):

        assert expect_error(
            AddressDatabaseError,
            delete_address,
            user1,
            new_home["id"]
        )

    assert get_addresses(user1) == before

    passed += 1
    print("PASS 27: SQLite failure rolled back")


    # Test 28: Failure after replacement selection

    before = get_addresses(user1)

    def fail_after_replacement(conn, user_id):

        ensure_default_address(
            conn,
            user_id
        )

        raise RuntimeError(
            "Failure after replacement selection"
        )

    with patch(
        "app.address_service.ensure_default_address",
        side_effect=fail_after_replacement
    ):

        assert expect_error(
            RuntimeError,
            delete_address,
            user1,
            new_home["id"]
        )

    assert get_addresses(user1) == before

    passed += 1
    print("PASS 28: Replacement transaction rolled back")


    # Test 29: Original default restored

    assert get_default_address(
        user1
    )["id"] == new_home["id"]

    assert count_default_addresses(user1) == 1

    passed += 1
    print("PASS 29: Original default restored")


    # Test 30: Unsupported city replacement allowed

    update_address(
        user1,
        new_office["id"],
        {
            "city": "Hapur",
            "state": "Uttar Pradesh",
            "postal_code": "245101",
            "latitude": 28.7306,
            "longitude": 77.7759
        }
    )

    set_test_creation_time(
        new_office["id"],
        "2020-01-01 00:00:00"
    )

    set_test_creation_time(
        new_college["id"],
        "2020-01-02 00:00:00"
    )

    delete_address(
        user1,
        new_home["id"]
    )

    replacement = get_default_address(user1)

    assert replacement["id"] == new_office["id"]

    assert replacement[
        "delivery_support"
    ]["supported"] is False

    passed += 1
    print("PASS 30: Unsupported city replacement allowed")


    # Test 31: Deterministic timestamp tie-breaker

    third = add_address(
        user1,
        create_address_input("Gym")
    )

    set_test_creation_time(
        new_college["id"],
        "2020-01-01 00:00:00"
    )

    set_test_creation_time(
        third["id"],
        "2020-01-01 00:00:00"
    )

    expected_id = min(
        new_college["id"],
        third["id"]
    )

    delete_address(
        user1,
        new_office["id"]
    )

    assert get_default_address(
        user1
    )["id"] == expected_id

    passed += 1
    print("PASS 31: Timestamp tie-breaker verified")


    # Test 32: Repair missing default during deletion

    conn = get_connection()

    try:

        conn.execute(
            """
            UPDATE customer_addresses
            SET is_default = 0
            WHERE user_id = ?
            """,
            (user1,)
        )

        conn.commit()

    finally:

        conn.close()

    assert get_default_address(user1) is None

    delete_address(
        user1,
        third["id"]
    )

    assert get_default_address(
        user1
    )["id"] == new_college["id"]

    passed += 1
    print("PASS 32: Missing default repaired during deletion")


    # Test 33: Deletion response structure preserved

    result = delete_address(
        user1,
        new_college["id"]
    )

    assert set(result.keys()) == {
        "message",
        "deleted",
        "address_id",
        "user_id",
        "was_default",
        "remaining_addresses"
    }

    assert result["was_default"] is True

    assert result["remaining_addresses"] == 0

    passed += 1
    print("PASS 33: Deletion response structure preserved")


    # Prepare concurrent deletion addresses

    concurrent_addresses = []

    for label in [
        "Home",
        "Office",
        "College",
        "Gym"
    ]:

        address = add_address(
            user3,
            create_address_input(label)
        )

        concurrent_addresses.append(address)


    # Test 34: Concurrent deletion

    address_ids = [
        address["id"]
        for address in concurrent_addresses[:3]
    ]

    def delete_concurrent_address(address_id):

        return delete_address(
            user3,
            address_id
        )

    with ThreadPoolExecutor(
        max_workers=3
    ) as executor:

        results = list(
            executor.map(
                delete_concurrent_address,
                address_ids
            )
        )

    assert len(results) == 3

    assert all(
        result["deleted"] is True
        for result in results
    )

    passed += 1
    print("PASS 34: Concurrent deletion successful")


    # Test 35: Concurrent replacement uniqueness

    assert count_customer_addresses(user3) == 1

    assert count_default_addresses(user3) == 1

    assert get_default_address(
        user3
    )["id"] == concurrent_addresses[3]["id"]

    passed += 1
    print("PASS 35: Concurrent replacement uniqueness verified")


    # Test 36: Final customer isolation

    assert get_default_address(user2) == other

    assert count_default_addresses(user2) == 1

    assert get_default_address(empty_user) is None

    passed += 1
    print("PASS 36: Final customer isolation verified")


    # Test 37: Global default address constraints

    conn = get_connection()

    try:

        duplicate_defaults = conn.execute(
            """
            SELECT user_id
            FROM customer_addresses
            WHERE is_default = 1
            GROUP BY user_id
            HAVING COUNT(*) > 1
            """
        ).fetchall()

        missing_defaults = conn.execute(
            """
            SELECT user_id
            FROM customer_addresses
            GROUP BY user_id
            HAVING SUM(is_default) = 0
            """
        ).fetchall()

        assert duplicate_defaults == []

        assert missing_defaults == []

    finally:

        conn.close()

    passed += 1
    print("PASS 37: Global default constraints verified")


    # Test 38: Database integrity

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
    print("PASS 38: Database integrity verified")


    assert passed == 38

    return passed


# Execute tests inside isolated temporary database

def run_tests():

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory(
        prefix="twiggy_default_replacement_"
    ) as temp_directory:

        temporary_db_path = (
            Path(temp_directory)
            / "default_replacement.db"
        )


        with patch.object(
            database,
            "DB_PATH",
            temporary_db_path
        ):

            create_users_table()

            create_customer_profile_tables()

            passed = run_replacement_tests()


    # Test 39: Temporary database cleanup

    assert database.DB_PATH == original_db_path

    assert not temporary_db_path.exists()

    assert not Path(temp_directory).exists()

    passed += 1
    print("PASS 39: Temporary database cleaned")


    # Test 40: Original database unchanged

    assert calculate_database_hash(
        original_db_path
    ) == original_hash

    passed += 1
    print("PASS 40: Original database unchanged")


    assert passed == 40

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} DEFAULT ADDRESS REPLACEMENT TESTS PASSED"
    )

    print("=" * 60)


# Execute tests directly

if __name__ == "__main__":

    run_tests()