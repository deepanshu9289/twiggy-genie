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
    get_default_address_row,
    CustomerNotFoundError,
    InactiveCustomerError
)

from test_complete_address import (
    create_sample_address
)

from test_add_address import (
    create_test_customer,
    count_customer_addresses,
    expect_error
)


# Calculate database fingerprint

def calculate_database_hash(file_path):

    return hashlib.sha256(
        Path(file_path).read_bytes()
    ).hexdigest()


# Create address input

def create_address_input(label):

    address = create_sample_address()

    address["label"] = label

    return address


# Count default addresses for a customer

def count_default_addresses(user_id):

    conn = get_connection()

    try:

        return conn.execute(
            """
            SELECT COUNT(*)
            FROM customer_addresses
            WHERE user_id = ?
            AND is_default = 1
            """,
            (user_id,)
        ).fetchone()[0]

    finally:

        conn.close()


# Run automatic default address tests

def run_automatic_default_tests():

    passed = 0

    user1 = str(uuid4())
    user2 = str(uuid4())
    user3 = str(uuid4())
    inactive_user = str(uuid4())
    unknown_user = str(uuid4())

    create_test_customer(user1)
    create_test_customer(user2)
    create_test_customer(user3)
    create_test_customer(inactive_user, 0)


    # Test 1: Initially no default address

    assert count_default_addresses(user1) == 0

    passed += 1
    print("PASS 1: Initially no default address")


    # Test 2: First address becomes default

    home = add_address(
        user1,
        create_address_input("Home")
    )

    assert home["is_default"] is True

    passed += 1
    print("PASS 2: First address automatically default")


    # Test 3: Default persisted in database

    assert count_default_addresses(user1) == 1

    passed += 1
    print("PASS 3: Default address persisted")


    # Test 4: Second address is non-default

    office = add_address(
        user1,
        create_address_input("Office")
    )

    assert office["is_default"] is False

    passed += 1
    print("PASS 4: Second address is non-default")


    # Test 5: Third address is non-default

    college = add_address(
        user1,
        create_address_input("College")
    )

    assert college["is_default"] is False

    passed += 1
    print("PASS 5: Third address is non-default")


    # Test 6: Original default remains unchanged

    retrieved = get_address_by_id(
        user1,
        home["id"]
    )

    assert retrieved == home

    passed += 1
    print("PASS 6: Original default preserved")


    # Test 7: Exactly one default address

    assert count_default_addresses(user1) == 1

    assert count_customer_addresses(user1) == 3

    passed += 1
    print("PASS 7: Exactly one default address")


    # Test 8: Default appears first in address list

    result = get_addresses(user1)

    assert result["addresses"][0]["id"] == (
        home["id"]
    )

    passed += 1
    print("PASS 8: Default address listed first")


    # Test 9: Independent customer default

    other = add_address(
        user2,
        create_address_input("Home")
    )

    assert other["is_default"] is True

    passed += 1
    print("PASS 9: Independent customer default")


    # Test 10: Customer isolation preserved

    assert count_default_addresses(user1) == 1

    assert count_default_addresses(user2) == 1

    assert get_address_by_id(
        user1,
        home["id"]
    ) == home

    passed += 1
    print("PASS 10: Customer isolation preserved")


    # Test 11: Unknown customer rejected

    assert expect_error(
        CustomerNotFoundError,
        add_address,
        unknown_user,
        create_address_input("Home")
    )

    passed += 1
    print("PASS 11: Unknown customer rejected")


    # Test 12: Inactive customer rejected

    assert expect_error(
        InactiveCustomerError,
        add_address,
        inactive_user,
        create_address_input("Home")
    )

    passed += 1
    print("PASS 12: Inactive customer rejected")


    # Test 13: Manual default injection rejected

    malicious_address = create_address_input(
        "Office"
    )

    malicious_address["is_default"] = True

    assert expect_error(
        ValueError,
        add_address,
        user1,
        malicious_address
    )

    assert count_default_addresses(user1) == 1

    passed += 1
    print("PASS 13: Manual default injection rejected")


    # Test 14: Failed default selection rollback

    count_before = count_customer_addresses(user3)

    with patch(
        "app.address_service.ensure_default_address",
        side_effect=RuntimeError(
            "Simulated default selection failure"
        )
    ):

        assert expect_error(
            RuntimeError,
            add_address,
            user3,
            create_address_input("Home")
        )

    assert count_customer_addresses(
        user3
    ) == count_before

    assert count_default_addresses(user3) == 0

    passed += 1
    print("PASS 14: Failed default selection rolled back")


    # Test 15: Concurrent first-address creation

    labels = [
        "Home",
        "Office",
        "College",
        "Gym"
    ]

    def create_concurrent_address(label):

        return add_address(
            user3,
            create_address_input(label)
        )

    with ThreadPoolExecutor(
        max_workers=4
    ) as executor:

        addresses = list(
            executor.map(
                create_concurrent_address,
                labels
            )
        )

    assert len(addresses) == 4

    assert count_customer_addresses(user3) == 4

    passed += 1
    print("PASS 15: Concurrent creation successful")


    # Test 16: Concurrent default uniqueness

    assert count_default_addresses(user3) == 1

    assert sum(
        address["is_default"]
        for address in addresses
    ) == 1

    passed += 1
    print("PASS 16: Concurrent default uniqueness verified")


    # Test 17: Existing missing default repaired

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

        conn.execute(
            """
            UPDATE customer_addresses
            SET created_at = ?
            WHERE id = ?
            """,
            (
                "2000-01-01 00:00:00",
                home["id"]
            )
        )

        conn.commit()

    finally:

        conn.close()

    assert count_default_addresses(user1) == 0

    new_address = add_address(
        user1,
        create_address_input("Gym")
    )

    assert new_address["is_default"] is False

    assert count_default_addresses(user1) == 1

    conn = get_connection()

    try:

        default_row = get_default_address_row(
            conn,
            user1
        )

        assert default_row["id"] == home["id"]

    finally:

        conn.close()

    passed += 1
    print("PASS 17: Existing missing default repaired")


    # Test 18: Database integrity

    conn = get_connection()

    try:

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    finally:

        conn.close()

    passed += 1
    print("PASS 18: Database integrity verified")


    assert passed == 18

    return passed


# Execute tests inside isolated database

def run_tests():

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )

    with TemporaryDirectory(
        prefix="twiggy_automatic_default_"
    ) as temp_directory:

        temporary_db_path = (
            Path(temp_directory)
            / "automatic_default.db"
        )

        with patch.object(
            database,
            "DB_PATH",
            temporary_db_path
        ):

            create_users_table()

            create_customer_profile_tables()

            passed = run_automatic_default_tests()


    # Test 19: Temporary database cleanup

    assert database.DB_PATH == original_db_path

    assert not temporary_db_path.exists()

    assert not Path(temp_directory).exists()

    passed += 1
    print("PASS 19: Temporary database cleaned")


    # Test 20: Original database unchanged

    assert calculate_database_hash(
        original_db_path
    ) == original_hash

    passed += 1
    print("PASS 20: Original database unchanged")


    assert passed == 20

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} AUTOMATIC DEFAULT ADDRESS TESTS PASSED"
    )

    print("=" * 60)


# Execute tests directly

if __name__ == "__main__":

    run_tests()