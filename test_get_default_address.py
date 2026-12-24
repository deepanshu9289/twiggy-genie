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
    get_address_by_id,
    get_default_address,
    update_address,
    delete_address,
    CustomerNotFoundError,
    InactiveCustomerError,
    AddressDatabaseError
)

from test_complete_address import (
    create_sample_address
)

from test_add_address import (
    create_test_customer,
    count_customer_addresses,
    expect_error
)

from test_automatic_default_address import (
    count_default_addresses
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


# Run default address retrieval tests

def run_default_retrieval_tests():

    passed = 0


    # Generate temporary customer identifiers

    user1 = str(uuid4())
    user2 = str(uuid4())
    empty_user = str(uuid4())
    inactive_user = str(uuid4())
    unknown_user = str(uuid4())


    # Create temporary customers

    create_test_customer(user1)
    create_test_customer(user2)
    create_test_customer(empty_user)
    create_test_customer(inactive_user, 0)


    # Test 1: Customer without addresses

    assert get_default_address(
        empty_user
    ) is None

    passed += 1
    print("PASS 1: Empty customer returns None")


    # Test 2: Retrieve first default address

    home = add_address(
        user1,
        create_address_input("Home")
    )

    assert get_default_address(user1) == home

    passed += 1
    print("PASS 2: First default address retrieved")


    # Test 3: Default flag verified

    result = get_default_address(user1)

    assert result["is_default"] is True

    passed += 1
    print("PASS 3: Default flag verified")


    # Test 4: Correct customer ownership

    assert result["user_id"] == user1

    passed += 1
    print("PASS 4: Customer ownership verified")


    # Test 5: Correct address identifier

    assert result["id"] == home["id"]

    passed += 1
    print("PASS 5: Address identifier verified")


    # Test 6: Multiple addresses

    office = add_address(
        user1,
        create_address_input("Office")
    )

    college = add_address(
        user1,
        create_address_input("College")
    )

    assert get_default_address(user1) == home

    passed += 1
    print("PASS 6: Default preserved with multiple addresses")


    # Test 7: Independent customer default

    other = add_address(
        user2,
        create_address_input("Home")
    )

    assert get_default_address(user2) == other

    passed += 1
    print("PASS 7: Independent customer default retrieved")


    # Test 8: Customer isolation

    assert get_default_address(user1)["id"] != (
        get_default_address(user2)["id"]
    )

    passed += 1
    print("PASS 8: Customer isolation verified")


    # Test 9: Individual retrieval consistency

    assert get_default_address(user1) == (
        get_address_by_id(
            user1,
            home["id"]
        )
    )

    passed += 1
    print("PASS 9: Individual retrieval consistency")


    # Test 10: Address list consistency

    result = get_addresses(user1)

    assert result["addresses"][0] == (
        get_default_address(user1)
    )

    passed += 1
    print("PASS 10: Address list consistency")


    # Test 11: Supported delivery city

    result = get_default_address(user1)

    assert result[
        "delivery_support"
    ]["supported"] is True

    passed += 1
    print("PASS 11: Supported delivery city verified")


    # Test 12: Updated default address retrieved

    updated = update_address(
        user1,
        home["id"],
        {
            "recipient_name": "Amit Kumar",
            "label": "Gym"
        }
    )

    assert get_default_address(user1) == updated

    assert updated["is_default"] is True

    passed += 1
    print("PASS 12: Updated default address retrieved")


    # Test 13: Unsupported delivery city

    updated = update_address(
        user1,
        home["id"],
        {
            "city": "Hapur",
            "state": "Uttar Pradesh",
            "postal_code": "245101",
            "latitude": 28.7306,
            "longitude": 77.7759
        }
    )

    result = get_default_address(user1)

    assert result == updated

    assert result[
        "delivery_support"
    ]["supported"] is False

    passed += 1
    print("PASS 13: Unsupported default address retrieved")


    # Test 14: Unknown customer rejected

    assert expect_error(
        CustomerNotFoundError,
        get_default_address,
        unknown_user
    )

    passed += 1
    print("PASS 14: Unknown customer rejected")


    # Test 15: Inactive customer rejected

    assert expect_error(
        InactiveCustomerError,
        get_default_address,
        inactive_user
    )

    passed += 1
    print("PASS 15: Inactive customer rejected")


    # Test 16: Invalid customer identifiers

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
            get_default_address,
            invalid_id
        )

    passed += 1
    print("PASS 16: Invalid identifiers rejected")


    # Test 17: SQL injection rejected

    for malicious_id in [
        "' OR 1=1 --",
        "1 OR 1=1",
        "'; DROP TABLE users; --"
    ]:

        assert expect_error(
            ValueError,
            get_default_address,
            malicious_id
        )

    passed += 1
    print("PASS 17: SQL injection inputs rejected")


    # Test 18: UUID normalization

    normalized_result = get_default_address(
        "  " + user1.upper() + "  "
    )

    assert normalized_result == (
        get_default_address(user1)
    )

    passed += 1
    print("PASS 18: UUID normalization verified")


    # Test 19: Sensitive fields excluded

    result = get_default_address(user1)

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
    print("PASS 19: Sensitive fields excluded")


    # Test 20: Read-only retrieval

    before = get_addresses(user1)

    for _ in range(5):

        get_default_address(user1)

    after = get_addresses(user1)

    assert before == after

    assert count_default_addresses(user1) == 1

    passed += 1
    print("PASS 20: Read-only retrieval verified")


    # Test 21: Missing default does not modify addresses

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

    assert count_default_addresses(user1) == 0

    assert count_customer_addresses(user1) == 3

    passed += 1
    print("PASS 21: Missing default remains unchanged")


    # Test 22: Database exception handling

    with patch(
        "app.address_service.get_default_address_row",
        side_effect=sqlite3.OperationalError(
            "Simulated database failure"
        )
    ):

        assert expect_error(
            AddressDatabaseError,
            get_default_address,
            user2
        )

    assert get_default_address(user2) == other

    passed += 1
    print("PASS 22: Database exception handled")


    # Test 23: Delete only default address

    deleted = delete_address(
        user2,
        other["id"]
    )

    assert deleted["deleted"] is True

    assert get_default_address(user2) is None

    assert count_customer_addresses(user2) == 0

    passed += 1
    print("PASS 23: Deleted default address unavailable")


    assert passed == 23

    return passed


# Run tests inside isolated temporary database

def run_tests():

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory(
        prefix="twiggy_get_default_"
    ) as temp_directory:

        temporary_db_path = (
            Path(temp_directory)
            / "get_default_address.db"
        )


        with patch.object(
            database,
            "DB_PATH",
            temporary_db_path
        ):

            create_users_table()

            create_customer_profile_tables()

            passed = run_default_retrieval_tests()


    # Test 24: Temporary database cleanup

    assert database.DB_PATH == original_db_path

    assert not temporary_db_path.exists()

    assert not Path(temp_directory).exists()

    passed += 1
    print("PASS 24: Temporary database cleaned")


    # Test 25: Original database unchanged

    assert calculate_database_hash(
        original_db_path
    ) == original_hash

    passed += 1
    print("PASS 25: Original database unchanged")


    assert passed == 25

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} GET DEFAULT ADDRESS TESTS PASSED"
    )

    print("=" * 60)


# Execute tests directly

if __name__ == "__main__":

    run_tests()