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
    update_address,
    delete_address,
    CustomerNotFoundError,
    InactiveCustomerError,
    AddressNotFoundError,
    AddressDatabaseError
)

from test_complete_address import (
    create_sample_address
)

from test_add_address import (
    expect_error,
    create_test_customer,
    count_customer_addresses
)


# Calculate database fingerprint

def calculate_database_hash(file_path):

    return hashlib.sha256(
        Path(file_path).read_bytes()
    ).hexdigest()


# Run address security tests

def run_security_tests():

    passed = 0


    # Generate temporary customer identifiers

    user1 = str(uuid4())
    user2 = str(uuid4())
    inactive_user = str(uuid4())
    unknown_user = str(uuid4())
    empty_user = str(uuid4())


    # Create temporary customers

    create_test_customer(user1)
    create_test_customer(user2)
    create_test_customer(inactive_user, 0)
    create_test_customer(empty_user)


    # Create Home address

    home_input = create_sample_address()
    home_input["label"] = "Home"

    home = add_address(user1, home_input)


    # Create Office address

    office_input = create_sample_address()
    office_input["label"] = "Office"

    office = add_address(user1, office_input)


    # Create another customer's address

    other = add_address(
        user2,
        create_sample_address()
    )


    # Test 1: Initial customer isolation

    assert count_customer_addresses(user1) == 2
    assert count_customer_addresses(user2) == 1

    passed += 1
    print("PASS 1: Initial customer isolation")


    # Test 2: First customer listing

    result = get_addresses(user1)

    assert result["total_addresses"] == 2

    assert all(
        address["user_id"] == user1
        for address in result["addresses"]
    )

    passed += 1
    print("PASS 2: First customer listing isolated")


    # Test 3: Second customer listing

    result = get_addresses(user2)

    assert result["total_addresses"] == 1
    assert result["addresses"][0]["id"] == other["id"]

    passed += 1
    print("PASS 3: Second customer listing isolated")


    # Test 4: Empty customer isolation

    result = get_addresses(empty_user)

    assert result["total_addresses"] == 0
    assert result["addresses"] == []

    passed += 1
    print("PASS 4: Empty customer isolated")


    # Test 5: Authorized retrieval

    assert get_address_by_id(
        user1,
        home["id"]
    ) == home

    passed += 1
    print("PASS 5: Authorized retrieval allowed")


    # Test 6: Unauthorized retrieval

    assert expect_error(
        AddressNotFoundError,
        get_address_by_id,
        user1,
        other["id"]
    )

    passed += 1
    print("PASS 6: Unauthorized retrieval rejected")


    # Test 7: Reverse unauthorized retrieval

    assert expect_error(
        AddressNotFoundError,
        get_address_by_id,
        user2,
        home["id"]
    )

    passed += 1
    print("PASS 7: Reverse retrieval rejected")


    # Test 8: Unauthorized update

    assert expect_error(
        AddressNotFoundError,
        update_address,
        user1,
        other["id"],
        {"label": "Office"}
    )

    passed += 1
    print("PASS 8: Unauthorized update rejected")


    # Test 9: Reverse unauthorized update

    assert expect_error(
        AddressNotFoundError,
        update_address,
        user2,
        home["id"],
        {"label": "Office"}
    )

    passed += 1
    print("PASS 9: Reverse update rejected")


    # Test 10: Unauthorized deletion

    assert expect_error(
        AddressNotFoundError,
        delete_address,
        user1,
        other["id"]
    )

    passed += 1
    print("PASS 10: Unauthorized deletion rejected")


    # Test 11: Reverse unauthorized deletion

    assert expect_error(
        AddressNotFoundError,
        delete_address,
        user2,
        home["id"]
    )

    passed += 1
    print("PASS 11: Reverse deletion rejected")


    # Test 12: Unauthorized operations preserve data

    assert get_address_by_id(
        user1,
        home["id"]
    ) == home

    assert get_address_by_id(
        user2,
        other["id"]
    ) == other

    passed += 1
    print("PASS 12: Unauthorized operations preserve data")


    # Test 13: Ownership injection during creation

    malicious_address = create_sample_address()
    malicious_address["user_id"] = user2

    assert expect_error(
        ValueError,
        add_address,
        user1,
        malicious_address
    )

    passed += 1
    print("PASS 13: Creation ownership injection rejected")


    # Test 14: Protected creation fields

    for field in [
        "id",
        "is_default",
        "created_at",
        "updated_at"
    ]:

        malicious_address = create_sample_address()
        malicious_address[field] = "unauthorized"

        assert expect_error(
            ValueError,
            add_address,
            user1,
            malicious_address
        )

    passed += 1
    print("PASS 14: Protected creation fields rejected")


    # Test 15: Ownership modification

    assert expect_error(
        ValueError,
        update_address,
        user1,
        home["id"],
        {"user_id": user2}
    )

    passed += 1
    print("PASS 15: Ownership modification rejected")


    # Test 16: Protected update fields

    for field in [
        "id",
        "is_default",
        "created_at",
        "updated_at"
    ]:

        assert expect_error(
            ValueError,
            update_address,
            user1,
            home["id"],
            {field: "unauthorized"}
        )

    passed += 1
    print("PASS 16: Protected update fields rejected")


    # Test 17: Mixed valid and protected fields

    assert expect_error(
        ValueError,
        update_address,
        user1,
        home["id"],
        {
            "label": "Office",
            "user_id": user2
        }
    )

    assert get_address_by_id(
        user1,
        home["id"]
    ) == home

    passed += 1
    print("PASS 17: Mixed unauthorized update rejected")


    # Test 18: Unknown creation fields

    malicious_address = create_sample_address()
    malicious_address["admin"] = True

    assert expect_error(
        ValueError,
        add_address,
        user1,
        malicious_address
    )

    passed += 1
    print("PASS 18: Unknown creation fields rejected")


    # Test 19: Unknown update fields

    assert expect_error(
        ValueError,
        update_address,
        user1,
        home["id"],
        {"admin": True}
    )

    passed += 1
    print("PASS 19: Unknown update fields rejected")


    # Define all CRUD operations

    operations = [
        (
            add_address,
            (create_sample_address(),)
        ),
        (
            get_addresses,
            ()
        ),
        (
            get_address_by_id,
            (home["id"],)
        ),
        (
            update_address,
            (home["id"], {"label": "Office"})
        ),
        (
            delete_address,
            (home["id"],)
        )
    ]


    # Test 20: Unknown customer across CRUD

    for function, arguments in operations:

        assert expect_error(
            CustomerNotFoundError,
            function,
            unknown_user,
            *arguments
        )

    passed += 1
    print("PASS 20: Unknown customer blocked across CRUD")


    # Test 21: Inactive customer across CRUD

    for function, arguments in operations:

        assert expect_error(
            InactiveCustomerError,
            function,
            inactive_user,
            *arguments
        )

    passed += 1
    print("PASS 21: Inactive customer blocked across CRUD")


    # Test 22: Invalid customer identifiers

    for invalid_id in [
        None,
        True,
        123,
        "",
        [],
        {},
        "invalid-uuid"
    ]:

        for function, arguments in operations:

            assert expect_error(
                ValueError,
                function,
                invalid_id,
                *arguments
            )

    passed += 1
    print("PASS 22: Invalid customer identifiers rejected")


    # Test 23: Invalid address identifiers

    for invalid_id in [
        None,
        False,
        123,
        "",
        [],
        {},
        "invalid-uuid"
    ]:

        assert expect_error(
            ValueError,
            get_address_by_id,
            user1,
            invalid_id
        )

        assert expect_error(
            ValueError,
            update_address,
            user1,
            invalid_id,
            {"label": "Office"}
        )

        assert expect_error(
            ValueError,
            delete_address,
            user1,
            invalid_id
        )

    passed += 1
    print("PASS 23: Invalid address identifiers rejected")


    # Define SQL injection test inputs

    malicious_ids = [
        "' OR 1=1 --",
        "1 OR 1=1",
        "'; DROP TABLE users; --",
        "' UNION SELECT NULL --"
    ]


    # Test 24: Customer ID SQL injection

    for malicious_id in malicious_ids:

        for function, arguments in operations:

            assert expect_error(
                ValueError,
                function,
                malicious_id,
                *arguments
            )

    passed += 1
    print("PASS 24: Customer ID SQL injection rejected")


    # Test 25: Address ID SQL injection

    for malicious_id in malicious_ids:

        assert expect_error(
            ValueError,
            get_address_by_id,
            user1,
            malicious_id
        )

        assert expect_error(
            ValueError,
            update_address,
            user1,
            malicious_id,
            {"label": "Office"}
        )

        assert expect_error(
            ValueError,
            delete_address,
            user1,
            malicious_id
        )

    passed += 1
    print("PASS 25: Address ID SQL injection rejected")


    # Test 26: Invalid field values

    for updates in [
        {"phone": "12345"},
        {"postal_code": "000000"},
        {"latitude": 100},
        {"longitude": 200},
        {"recipient_name": None},
        {"city": "Mumbai"}
    ]:

        assert expect_error(
            ValueError,
            update_address,
            user1,
            home["id"],
            updates
        )

    passed += 1
    print("PASS 26: Invalid field values rejected")


    # Test 27: SQL-like text treated as data

    text_address = create_sample_address()

    text_address["address_line1"] = (
        "Flat 203 DROP TABLE users"
    )

    created = add_address(
        user1,
        text_address
    )

    assert created["address_line1"] == (
        "Flat 203 DROP TABLE users"
    )

    assert get_address_by_id(
        user1,
        created["id"]
    ) == created

    delete_address(user1, created["id"])

    passed += 1
    print("PASS 27: SQL-like text treated as data")


    # Test 28: Identical retrieval errors

    missing_id = str(uuid4())
    messages = []

    for address_id in [
        missing_id,
        other["id"]
    ]:

        try:

            get_address_by_id(
                user1,
                address_id
            )

        except AddressNotFoundError as error:

            messages.append(str(error))

    assert messages == [
        "Address not found.",
        "Address not found."
    ]

    passed += 1
    print("PASS 28: Retrieval privacy-safe errors")


    # Test 29: Identical update errors

    messages = []

    for address_id in [
        missing_id,
        other["id"]
    ]:

        try:

            update_address(
                user1,
                address_id,
                {"label": "Office"}
            )

        except AddressNotFoundError as error:

            messages.append(str(error))

    assert messages == [
        "Address not found.",
        "Address not found."
    ]

    passed += 1
    print("PASS 29: Update privacy-safe errors")


    # Test 30: Identical deletion errors

    messages = []

    for address_id in [
        missing_id,
        other["id"]
    ]:

        try:

            delete_address(
                user1,
                address_id
            )

        except AddressNotFoundError as error:

            messages.append(str(error))

    assert messages == [
        "Address not found.",
        "Address not found."
    ]

    passed += 1
    print("PASS 30: Deletion privacy-safe errors")


    # Test 31: Sensitive authentication fields

    sensitive_fields = {
        "password",
        "password_hash",
        "access_token",
        "refresh_token",
        "jwt_secret"
    }

    for address in get_addresses(user1)["addresses"]:

        assert not (
            sensitive_fields & set(address.keys())
        )

    assert not (
        sensitive_fields
        & set(
            get_address_by_id(
                user1,
                home["id"]
            ).keys()
        )
    )

    passed += 1
    print("PASS 31: Sensitive authentication fields excluded")


    # Test 32: Failed creation rollback

    count_before = count_customer_addresses(user1)

    with patch(
        "app.address_service.enrich_address_with_delivery_support",
        side_effect=RuntimeError(
            "Simulated creation failure"
        )
    ):

        assert expect_error(
            RuntimeError,
            add_address,
            user1,
            create_sample_address()
        )

    assert count_customer_addresses(user1) == count_before

    passed += 1
    print("PASS 32: Failed creation rolled back")


    # Test 33: Failed update rollback

    before = get_address_by_id(
        user1,
        home["id"]
    )

    with patch(
        "app.address_service.enrich_address_with_delivery_support",
        side_effect=RuntimeError(
            "Simulated update failure"
        )
    ):

        assert expect_error(
            RuntimeError,
            update_address,
            user1,
            home["id"],
            {"label": "Gym"}
        )

    assert get_address_by_id(
        user1,
        home["id"]
    ) == before

    passed += 1
    print("PASS 33: Failed update rolled back")


    # Test 34: SQLite exception rollback

    with patch(
        "app.address_service.enrich_address_with_delivery_support",
        side_effect=sqlite3.OperationalError(
            "Simulated SQLite failure"
        )
    ):

        assert expect_error(
            AddressDatabaseError,
            update_address,
            user1,
            home["id"],
            {"label": "College"}
        )

    assert get_address_by_id(
        user1,
        home["id"]
    ) == before

    passed += 1
    print("PASS 34: SQLite exception rollback verified")


    # Test 35: Failed deletion rollback

    class FailingConnection:

        def __init__(self, connection):

            self.connection = connection


        def execute(self, sql, parameters=()):

            if "SELECT COUNT(*)" in sql:

                raise RuntimeError(
                    "Simulated deletion failure"
                )

            return self.connection.execute(
                sql,
                parameters
            )


        def commit(self):

            return self.connection.commit()


        def rollback(self):

            return self.connection.rollback()


        def close(self):

            return self.connection.close()


    with patch(
        "app.address_service.get_connection",
        side_effect=lambda: FailingConnection(
            get_connection()
        )
    ):

        assert expect_error(
            RuntimeError,
            delete_address,
            user1,
            home["id"]
        )

    assert get_address_by_id(
        user1,
        home["id"]
    ) == before

    passed += 1
    print("PASS 35: Failed deletion rolled back")


    # Test 36: Deactivated customer with addresses

    conn = get_connection()

    try:

        conn.execute(
            """
            UPDATE users
            SET is_active = 0
            WHERE id = ?
            """,
            (user1,)
        )

        conn.commit()

    finally:

        conn.close()


    for function, arguments in operations:

        assert expect_error(
            InactiveCustomerError,
            function,
            user1,
            *arguments
        )

    assert count_customer_addresses(user1) == 2

    passed += 1
    print("PASS 36: Deactivated customer blocked")


    # Reactivate temporary customer

    conn = get_connection()

    try:

        conn.execute(
            """
            UPDATE users
            SET is_active = 1
            WHERE id = ?
            """,
            (user1,)
        )

        conn.commit()

    finally:

        conn.close()


    # Test 37: Reactivated customer access

    assert get_address_by_id(
        user1,
        home["id"]
    ) == home

    passed += 1
    print("PASS 37: Reactivated customer access restored")


    # Test 38: Authorized update

    updated = update_address(
        user1,
        home["id"],
        {"label": "Gym"}
    )

    assert updated["label"] == "Gym"
    assert updated["user_id"] == user1

    passed += 1
    print("PASS 38: Authorized update successful")


    # Test 39: Authorized deletion

    deleted = delete_address(
        user1,
        office["id"]
    )

    assert deleted["deleted"] is True
    assert deleted["remaining_addresses"] == 1

    passed += 1
    print("PASS 39: Authorized deletion successful")


    # Test 40: Other customer unaffected

    assert get_address_by_id(
        user2,
        other["id"]
    ) == other

    assert count_customer_addresses(user2) == 1

    passed += 1
    print("PASS 40: Other customer remains unaffected")


    # Test 41: Foreign key protection

    conn = get_connection()

    try:

        assert conn.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0] == 1

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    finally:

        conn.close()

    passed += 1
    print("PASS 41: Foreign key protection verified")


    # Test 42: Temporary database integrity

    conn = get_connection()

    try:

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

    finally:

        conn.close()

    passed += 1
    print("PASS 42: Temporary database integrity verified")


    # Verify security test count

    assert passed == 42

    return passed


# Run tests inside an isolated temporary database

def run_tests():

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    # Create temporary testing directory

    with TemporaryDirectory(
        prefix="twiggy_address_security_"
    ) as temp_directory:

        temporary_db_path = (
            Path(temp_directory)
            / "address_security.db"
        )


        # Temporarily replace database path

        with patch.object(
            database,
            "DB_PATH",
            temporary_db_path
        ):

            create_users_table()
            create_customer_profile_tables()

            print(
                "\nIsolated security database created.\n"
            )

            passed = run_security_tests()


        # Test 43: Original database path restored

        assert database.DB_PATH == original_db_path

        passed += 1
        print("PASS 43: Original database path restored")


    # Test 44: Temporary database removed

    assert not temporary_db_path.exists()
    assert not Path(temp_directory).exists()

    passed += 1
    print("PASS 44: Temporary database removed")


    # Test 45: Original database file unchanged

    final_hash = calculate_database_hash(
        original_db_path
    )

    assert original_hash == final_hash

    passed += 1
    print("PASS 45: Original database file unchanged")


    # Verify final test count

    assert passed == 45

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} ADDRESS SECURITY TESTS PASSED"
    )

    print("=" * 60)


# Run tests directly

if __name__ == "__main__":

    run_tests()