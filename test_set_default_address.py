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


# Run default address switching tests

def run_set_default_tests():

    passed = 0


    # Generate temporary customer identifiers

    user1 = str(uuid4())
    user2 = str(uuid4())
    empty_user = str(uuid4())
    inactive_user = str(uuid4())
    unknown_user = str(uuid4())
    unknown_address = str(uuid4())


    # Create temporary customers

    create_test_customer(user1)
    create_test_customer(user2)
    create_test_customer(empty_user)
    create_test_customer(inactive_user)


    # Create temporary addresses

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

    other = add_address(
        user2,
        create_address_input("Home")
    )

    inactive_home = add_address(
        inactive_user,
        create_address_input("Home")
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


    # Test 1: Initial default address

    assert get_default_address(user1) == home

    passed += 1
    print("PASS 1: Initial default verified")


    # Test 2: Change default to Office

    result = set_default_address(
        user1,
        office["id"]
    )

    assert result["id"] == office["id"]

    assert result["is_default"] is True

    passed += 1
    print("PASS 2: Default changed to Office")


    # Test 3: Previous default cleared

    assert get_address_by_id(
        user1,
        home["id"]
    )["is_default"] is False

    passed += 1
    print("PASS 3: Previous default cleared")


    # Test 4: Exactly one default

    assert count_default_addresses(user1) == 1

    passed += 1
    print("PASS 4: Exactly one default verified")


    # Test 5: Default retrieval consistency

    assert get_default_address(user1) == result

    passed += 1
    print("PASS 5: Default retrieval consistent")


    # Test 6: Address list ordering

    assert get_addresses(
        user1
    )["addresses"][0]["id"] == office["id"]

    passed += 1
    print("PASS 6: Default appears first")


    # Test 7: No address deleted

    assert count_customer_addresses(user1) == 3

    passed += 1
    print("PASS 7: All addresses preserved")


    # Test 8: Other customer unaffected

    assert get_default_address(user2) == other

    passed += 1
    print("PASS 8: Other customer unaffected")


    # Test 9: Change default to College

    result = set_default_address(
        user1,
        college["id"]
    )

    assert result["id"] == college["id"]

    assert result["is_default"] is True

    passed += 1
    print("PASS 9: Default changed to College")


    # Test 10: Office no longer default

    assert get_address_by_id(
        user1,
        office["id"]
    )["is_default"] is False

    passed += 1
    print("PASS 10: Office default cleared")


    # Test 11: Switch back to Home

    result = set_default_address(
        user1,
        home["id"]
    )

    assert result["id"] == home["id"]

    assert result["is_default"] is True

    passed += 1
    print("PASS 11: Default switched back to Home")


    # Test 12: Selecting current default is idempotent

    before = get_addresses(user1)

    with patch(
        "app.address_service.clear_default_address"
    ) as mocked_clear:

        result = set_default_address(
            user1,
            home["id"]
        )

        mocked_clear.assert_not_called()

    after = get_addresses(user1)

    assert before == after

    assert result == get_default_address(user1)

    passed += 1
    print("PASS 12: Repeated selection is idempotent")


    # Test 13: Address data preserved

    current_home = get_address_by_id(
        user1,
        home["id"]
    )

    for field in home:

        if field not in {
            "is_default",
            "updated_at"
        }:

            assert current_home[field] == home[field]

    passed += 1
    print("PASS 13: Address data preserved")


    # Test 14: Cross-customer selection rejected

    assert expect_error(
        AddressNotFoundError,
        set_default_address,
        user1,
        other["id"]
    )

    passed += 1
    print("PASS 14: Cross-customer selection rejected")


    # Test 15: Reverse cross-customer selection rejected

    assert expect_error(
        AddressNotFoundError,
        set_default_address,
        user2,
        home["id"]
    )

    passed += 1
    print("PASS 15: Reverse ownership violation rejected")


    # Test 16: Nonexistent address rejected

    assert expect_error(
        AddressNotFoundError,
        set_default_address,
        user1,
        unknown_address
    )

    passed += 1
    print("PASS 16: Nonexistent address rejected")


    # Test 17: Empty customer cannot select foreign address

    assert expect_error(
        AddressNotFoundError,
        set_default_address,
        empty_user,
        home["id"]
    )

    passed += 1
    print("PASS 17: Empty customer ownership protected")


    # Test 18: Unknown customer rejected

    assert expect_error(
        CustomerNotFoundError,
        set_default_address,
        unknown_user,
        home["id"]
    )

    passed += 1
    print("PASS 18: Unknown customer rejected")


    # Test 19: Inactive customer rejected

    assert expect_error(
        InactiveCustomerError,
        set_default_address,
        inactive_user,
        inactive_home["id"]
    )

    passed += 1
    print("PASS 19: Inactive customer rejected")


    # Test 20: Invalid customer identifiers

    for invalid_id in [
        None,
        True,
        False,
        123,
        "",
        [],
        {},
        "invalid-uuid"
    ]:

        assert expect_error(
            ValueError,
            set_default_address,
            invalid_id,
            home["id"]
        )

    passed += 1
    print("PASS 20: Invalid customer identifiers rejected")


    # Test 21: Invalid address identifiers

    for invalid_id in [
        None,
        True,
        False,
        123,
        "",
        [],
        {},
        "invalid-uuid"
    ]:

        assert expect_error(
            ValueError,
            set_default_address,
            user1,
            invalid_id
        )

    passed += 1
    print("PASS 21: Invalid address identifiers rejected")


    # Test 22: SQL injection inputs rejected

    for malicious_id in [
        "' OR 1=1 --",
        "1 OR 1=1",
        "'; DROP TABLE users; --"
    ]:

        assert expect_error(
            ValueError,
            set_default_address,
            user1,
            malicious_id
        )

        assert expect_error(
            ValueError,
            set_default_address,
            malicious_id,
            home["id"]
        )

    passed += 1
    print("PASS 22: SQL injection inputs rejected")


    # Test 23: UUID normalization

    result = set_default_address(
        "  " + user1.upper() + "  ",
        "  " + office["id"].upper() + "  "
    )

    assert result["id"] == office["id"]

    assert result["user_id"] == user1

    passed += 1
    print("PASS 23: UUID normalization verified")


    # Test 24: Unsupported city can be default

    update_address(
        user1,
        college["id"],
        {
            "city": "Hapur",
            "state": "Uttar Pradesh",
            "postal_code": "245101",
            "latitude": 28.7306,
            "longitude": 77.7759
        }
    )

    result = set_default_address(
        user1,
        college["id"]
    )

    assert result["is_default"] is True

    assert result[
        "delivery_support"
    ]["supported"] is False

    passed += 1
    print("PASS 24: Unsupported city default allowed")


    # Test 25: Sensitive fields excluded

    sensitive_fields = {
        "password",
        "password_hash",
        "access_token",
        "refresh_token",
        "jwt_secret"
    }

    assert not (
        sensitive_fields & set(result.keys())
    )

    passed += 1
    print("PASS 25: Sensitive fields excluded")


    # Test 26: Runtime failure rollback

    before = get_addresses(user1)

    with patch(
        "app.address_service.enrich_address_with_delivery_support",
        side_effect=RuntimeError(
            "Simulated response failure"
        )
    ):

        assert expect_error(
            RuntimeError,
            set_default_address,
            user1,
            home["id"]
        )

    assert get_addresses(user1) == before

    passed += 1
    print("PASS 26: Runtime failure rolled back")


    # Test 27: SQLite failure rollback

    before = get_addresses(user1)

    with patch(
        "app.address_service.enrich_address_with_delivery_support",
        side_effect=sqlite3.OperationalError(
            "Simulated database failure"
        )
    ):

        assert expect_error(
            AddressDatabaseError,
            set_default_address,
            user1,
            office["id"]
        )

    assert get_addresses(user1) == before

    passed += 1
    print("PASS 27: SQLite failure rolled back")


    # Test 28: Restore default when marking fails

    before = get_addresses(user1)

    from app.address_service import (
        clear_default_address
    )

    def fail_after_clearing(conn, user_id):

        clear_default_address(
            conn,
            user_id
        )

        raise RuntimeError(
            "Simulated failure after clearing default"
        )

    with patch(
        "app.address_service.clear_default_address",
        side_effect=fail_after_clearing
    ):

        assert expect_error(
            RuntimeError,
            set_default_address,
            user1,
            home["id"]
        )

    assert get_addresses(user1) == before

    assert count_default_addresses(user1) == 1

    passed += 1
    print("PASS 28: Previous default restored")


    # Test 29: Select default when none exists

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

    result = set_default_address(
        user1,
        office["id"]
    )

    assert result["is_default"] is True

    assert count_default_addresses(user1) == 1

    passed += 1
    print("PASS 29: Missing default restored")


    # Test 30: Concurrent default switching

    address_ids = [
        home["id"],
        office["id"],
        college["id"],
        home["id"]
    ]

    def switch_default(address_id):

        return set_default_address(
            user1,
            address_id
        )

    with ThreadPoolExecutor(
        max_workers=4
    ) as executor:

        results = list(
            executor.map(
                switch_default,
                address_ids
            )
        )

    assert len(results) == 4

    assert all(
        result["is_default"] is True
        for result in results
    )

    passed += 1
    print("PASS 30: Concurrent switching successful")


    # Test 31: Concurrent default uniqueness

    assert count_default_addresses(user1) == 1

    assert get_default_address(
        user1
    )["id"] in address_ids

    assert count_customer_addresses(user1) == 3

    passed += 1
    print("PASS 31: Concurrent uniqueness verified")


    # Test 32: Final customer isolation

    assert get_default_address(user2) == other

    assert count_default_addresses(user2) == 1

    assert get_default_address(empty_user) is None

    passed += 1
    print("PASS 32: Final customer isolation verified")


    # Test 33: Database integrity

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
    print("PASS 33: Database integrity verified")


    assert passed == 33

    return passed


# Execute tests inside isolated temporary database

def run_tests():

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory(
        prefix="twiggy_set_default_"
    ) as temp_directory:

        temporary_db_path = (
            Path(temp_directory)
            / "set_default_address.db"
        )


        with patch.object(
            database,
            "DB_PATH",
            temporary_db_path
        ):

            create_users_table()

            create_customer_profile_tables()

            passed = run_set_default_tests()


    # Test 34: Temporary database cleanup

    assert database.DB_PATH == original_db_path

    assert not temporary_db_path.exists()

    assert not Path(temp_directory).exists()

    passed += 1
    print("PASS 34: Temporary database cleaned")


    # Test 35: Original database unchanged

    assert calculate_database_hash(
        original_db_path
    ) == original_hash

    passed += 1
    print("PASS 35: Original database unchanged")


    assert passed == 35

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} SET DEFAULT ADDRESS TESTS PASSED"
    )

    print("=" * 60)


# Execute tests directly

if __name__ == "__main__":

    run_tests()