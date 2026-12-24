import sqlite3
import hashlib

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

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
    repair_missing_default_addresses,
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
    create_address_input,
    count_default_addresses
)


# Calculate database fingerprint

def calculate_database_hash(file_path):

    return hashlib.sha256(
        Path(file_path).read_bytes()
    ).hexdigest()


# Change customer status for testing

def set_customer_status(user_id, status):

    conn = get_connection()

    try:

        conn.execute(
            """
            UPDATE users
            SET is_active = ?
            WHERE id = ?
            """,
            (status, user_id)
        )

        conn.commit()

    finally:

        conn.close()


# Capture exception message

def get_error_message(error_type, function, *args):

    try:

        function(*args)

    except error_type as error:

        return str(error)

    raise AssertionError(
        "Expected exception was not raised."
    )


# Execute default address security tests

def run_security_tests():

    passed = 0


    def report(message):

        nonlocal passed

        passed += 1

        print(f"PASS {passed}: {message}")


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


    # Create customer addresses

    home1 = add_address(
        user1,
        create_address_input("Home")
    )

    office1 = add_address(
        user1,
        create_address_input("Office")
    )

    home2 = add_address(
        user2,
        create_address_input("Home")
    )

    office2 = add_address(
        user2,
        create_address_input("Office")
    )

    inactive_home = add_address(
        inactive_user,
        create_address_input("Home")
    )


    # Deactivate temporary customer

    set_customer_status(
        inactive_user,
        0
    )


    # Test 1: First customer default ownership

    assert get_default_address(user1) == home1

    report("First customer default ownership verified")


    # Test 2: Second customer default ownership

    assert get_default_address(user2) == home2

    report("Second customer default ownership verified")


    # Test 3: Independent default addresses

    assert home1["id"] != home2["id"]

    assert count_default_addresses(user1) == 1

    assert count_default_addresses(user2) == 1

    report("Independent customer defaults verified")


    # Test 4: Authorized default switching

    result = set_default_address(
        user1,
        office1["id"]
    )

    assert result["id"] == office1["id"]

    assert result["user_id"] == user1

    assert result["is_default"] is True

    report("Authorized default switching successful")


    # Test 5: Foreign default selection rejected

    assert expect_error(
        AddressNotFoundError,
        set_default_address,
        user1,
        home2["id"]
    )

    report("Foreign default selection rejected")


    # Test 6: Foreign non-default selection rejected

    assert expect_error(
        AddressNotFoundError,
        set_default_address,
        user1,
        office2["id"]
    )

    report("Foreign non-default selection rejected")


    # Test 7: Reverse ownership violation rejected

    assert expect_error(
        AddressNotFoundError,
        set_default_address,
        user2,
        office1["id"]
    )

    report("Reverse ownership violation rejected")


    # Test 8: Foreign default retrieval rejected

    assert expect_error(
        AddressNotFoundError,
        get_address_by_id,
        user1,
        home2["id"]
    )

    report("Foreign address retrieval rejected")


    # Test 9: Foreign default modification rejected

    assert expect_error(
        AddressNotFoundError,
        update_address,
        user1,
        home2["id"],
        {"label": "Gym"}
    )

    report("Foreign address modification rejected")


    # Test 10: Foreign default deletion rejected

    assert expect_error(
        AddressNotFoundError,
        delete_address,
        user1,
        home2["id"]
    )

    report("Foreign default deletion rejected")


    # Test 11: Existing defaults preserved

    assert get_default_address(
        user1
    )["id"] == office1["id"]

    assert get_default_address(user2) == home2

    report("Existing defaults preserved")


    # Test 12: Empty customer isolation

    assert get_default_address(
        empty_user
    ) is None

    assert expect_error(
        AddressNotFoundError,
        set_default_address,
        empty_user,
        home1["id"]
    )

    report("Empty customer isolation verified")


    # Test 13: Unknown customer retrieval rejected

    assert expect_error(
        CustomerNotFoundError,
        get_default_address,
        unknown_user
    )

    report("Unknown customer retrieval rejected")


    # Test 14: Unknown customer switching rejected

    assert expect_error(
        CustomerNotFoundError,
        set_default_address,
        unknown_user,
        home1["id"]
    )

    report("Unknown customer switching rejected")


    # Test 15: Inactive customer retrieval rejected

    assert expect_error(
        InactiveCustomerError,
        get_default_address,
        inactive_user
    )

    report("Inactive customer retrieval rejected")


    # Test 16: Inactive customer switching rejected

    assert expect_error(
        InactiveCustomerError,
        set_default_address,
        inactive_user,
        inactive_home["id"]
    )

    report("Inactive customer switching rejected")


    # Test 17: Inactive customer deletion rejected

    assert expect_error(
        InactiveCustomerError,
        delete_address,
        inactive_user,
        inactive_home["id"]
    )

    report("Inactive customer deletion rejected")


    # Test 18: Invalid customer identifiers

    invalid_identifiers = [
        None,
        True,
        False,
        123,
        "",
        [],
        {},
        "invalid-uuid"
    ]

    for invalid_id in invalid_identifiers:

        assert expect_error(
            ValueError,
            get_default_address,
            invalid_id
        )

        assert expect_error(
            ValueError,
            set_default_address,
            invalid_id,
            home1["id"]
        )

    report("Invalid customer identifiers rejected")


    # Test 19: Invalid address identifiers

    for invalid_id in invalid_identifiers:

        assert expect_error(
            ValueError,
            set_default_address,
            user1,
            invalid_id
        )

    report("Invalid address identifiers rejected")


    # Test 20: SQL injection protection

    malicious_identifiers = [
        "' OR 1=1 --",
        "1 OR 1=1",
        "'; DROP TABLE users; --"
    ]

    for malicious_id in malicious_identifiers:

        assert expect_error(
            ValueError,
            get_default_address,
            malicious_id
        )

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
            home1["id"]
        )

    report("SQL injection inputs rejected")


    # Test 21: UUID normalization

    result = set_default_address(
        "  " + user1.upper() + "  ",
        "  " + home1["id"].upper() + "  "
    )

    assert result["id"] == home1["id"]

    assert result["user_id"] == user1

    report("UUID normalization verified")


    # Test 22: Protected default field on creation

    address = create_address_input("Gym")

    address["is_default"] = True

    assert expect_error(
        ValueError,
        add_address,
        user1,
        address
    )

    report("Protected default creation field rejected")


    # Test 23: Protected default field on update

    assert expect_error(
        ValueError,
        update_address,
        user1,
        office1["id"],
        {"is_default": True}
    )

    report("Protected default update field rejected")


    # Test 24: Customer ownership modification rejected

    assert expect_error(
        ValueError,
        update_address,
        user1,
        home1["id"],
        {"user_id": user2}
    )

    report("Customer ownership modification rejected")


    # Test 25: Other protected fields rejected

    protected_updates = [
        {"id": str(uuid4())},
        {"created_at": "2000-01-01 00:00:00"},
        {"updated_at": "2000-01-01 00:00:00"}
    ]

    for updates in protected_updates:

        assert expect_error(
            ValueError,
            update_address,
            user1,
            home1["id"],
            updates
        )

    report("System-managed fields protected")


    # Test 26: Mixed valid and protected updates

    before = get_addresses(user1)

    assert expect_error(
        ValueError,
        update_address,
        user1,
        home1["id"],
        {
            "label": "Gym",
            "is_default": False
        }
    )

    assert get_addresses(user1) == before

    report("Mixed protected updates rejected atomically")


    # Test 27: Missing and foreign address errors match

    missing_error = get_error_message(
        AddressNotFoundError,
        set_default_address,
        user1,
        unknown_address
    )

    foreign_error = get_error_message(
        AddressNotFoundError,
        set_default_address,
        user1,
        home2["id"]
    )

    assert missing_error == foreign_error

    report("Address existence information protected")


    # Test 28: Sensitive authentication fields excluded

    result = get_default_address(user1)

    sensitive_fields = {
        "password",
        "password_hash",
        "access_token",
        "refresh_token",
        "jwt_secret",
        "jwt_secret_key"
    }

    assert not (
        sensitive_fields & set(result.keys())
    )

    report("Sensitive authentication fields excluded")


    # Test 29: Unauthorized operation preserves all data

    before_user1 = get_addresses(user1)

    before_user2 = get_addresses(user2)

    assert expect_error(
        AddressNotFoundError,
        set_default_address,
        user1,
        office2["id"]
    )

    assert get_addresses(user1) == before_user1

    assert get_addresses(user2) == before_user2

    report("Unauthorized operation leaves data unchanged")


    # Test 30: Ownership checked before clearing default

    with patch(
        "app.address_service.clear_default_address"
    ) as mocked_clear:

        assert expect_error(
            AddressNotFoundError,
            set_default_address,
            user1,
            office2["id"]
        )

        mocked_clear.assert_not_called()

    report("Ownership verified before clearing default")


    # Test 31: Runtime failure preserves default

    before = get_addresses(user1)

    with patch(
        "app.address_service.enrich_address_with_delivery_support",
        side_effect=RuntimeError(
            "Simulated operation failure"
        )
    ):

        assert expect_error(
            RuntimeError,
            set_default_address,
            user1,
            office1["id"]
        )

    assert get_addresses(user1) == before

    report("Runtime failure preserves default")


    # Test 32: SQLite failure preserves default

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
            office1["id"]
        )

    assert get_addresses(user1) == before

    report("SQLite failure preserves default")


    # Test 33: Database prevents duplicate defaults

    before = get_addresses(user1)

    conn = get_connection()

    try:

        conn.execute("BEGIN IMMEDIATE")

        try:

            conn.execute(
                """
                UPDATE customer_addresses
                SET is_default = 1
                WHERE id = ?
                """,
                (office1["id"],)
            )

        except sqlite3.IntegrityError:

            conn.rollback()

        else:

            conn.rollback()

            raise AssertionError(
                "Duplicate default was accepted."
            )

    finally:

        conn.close()

    assert get_addresses(user1) == before

    report("Database duplicate default protection verified")


    # Test 34: Deactivated account loses access

    set_customer_status(
        user1,
        0
    )

    assert expect_error(
        InactiveCustomerError,
        get_default_address,
        user1
    )

    assert expect_error(
        InactiveCustomerError,
        set_default_address,
        user1,
        office1["id"]
    )

    assert expect_error(
        InactiveCustomerError,
        delete_address,
        user1,
        home1["id"]
    )

    report("Deactivated account access blocked")


    # Test 35: Reactivated account restores access

    set_customer_status(
        user1,
        1
    )

    assert get_default_address(
        user1
    )["id"] == home1["id"]

    assert count_customer_addresses(user1) == 2

    report("Reactivated account access restored")


    # Test 36: Maintenance preserves healthy defaults

    before_user1 = get_addresses(user1)

    before_user2 = get_addresses(user2)

    result = repair_missing_default_addresses()

    assert result["customers_repaired"] == 0

    assert get_addresses(user1) == before_user1

    assert get_addresses(user2) == before_user2

    report("Maintenance preserves healthy defaults")


    # Test 37: Final customer isolation

    assert get_default_address(user2) == home2

    assert count_default_addresses(user1) == 1

    assert count_default_addresses(user2) == 1

    assert count_customer_addresses(user1) == 2

    assert count_customer_addresses(user2) == 2

    report("Final customer isolation verified")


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

    report("Database integrity verified")


    assert passed == 38

    return passed


# Run tests inside isolated temporary database

def run_tests():

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory(
        prefix="twiggy_default_security_"
    ) as temp_directory:

        temporary_db_path = (
            Path(temp_directory)
            / "default_security.db"
        )


        with patch.object(
            database,
            "DB_PATH",
            temporary_db_path
        ):

            create_users_table()

            create_customer_profile_tables()

            passed = run_security_tests()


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
        f"ALL {passed} DEFAULT ADDRESS SECURITY TESTS PASSED"
    )

    print("=" * 60)


# Execute tests directly

if __name__ == "__main__":

    run_tests()