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
    update_address,
    delete_address,
    AddressNotFoundError,
    CustomerNotFoundError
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


# Create address with a custom label

def create_address_input(label):

    address = create_sample_address()

    address["label"] = label

    return address


# Execute complete address lifecycle tests

def run_lifecycle_tests():

    passed = 0


    # Generate temporary customer identifiers

    user1 = str(uuid4())
    user2 = str(uuid4())


    # Test 1: Create customer accounts

    create_test_customer(user1)
    create_test_customer(user2)

    passed += 1
    print("PASS 1: Customer accounts created")


    # Test 2: Initial empty address collection

    result = get_addresses(user1)

    assert result["total_addresses"] == 0
    assert result["addresses"] == []

    assert get_default_address(user1) is None

    passed += 1
    print("PASS 2: Initial address collection empty")


    # Test 3: Create Home address

    home = add_address(
        user1,
        create_address_input("Home")
    )

    assert home["label"] == "Home"
    assert home["user_id"] == user1
    assert home["is_default"] is True

    passed += 1
    print("PASS 3: Home address created as default")


    # Test 4: Create Office address

    office = add_address(
        user1,
        create_address_input("Office")
    )

    assert office["label"] == "Office"
    assert office["id"] != home["id"]
    assert office["is_default"] is False

    passed += 1
    print("PASS 4: Office address created")


    # Test 5: Create second customer address

    other = add_address(
        user2,
        create_address_input("Home")
    )

    assert other["user_id"] == user2
    assert other["is_default"] is True

    passed += 1
    print("PASS 5: Second customer address created")


    # Test 6: Retrieve multiple addresses

    result = get_addresses(user1)

    assert result["total_addresses"] == 2

    assert {
        address["id"]
        for address in result["addresses"]
    } == {
        home["id"],
        office["id"]
    }

    passed += 1
    print("PASS 6: Multiple addresses retrieved")


    # Test 7: Retrieve individual address

    assert get_address_by_id(
        user1,
        home["id"]
    ) == home

    passed += 1
    print("PASS 7: Individual address retrieved")


    # Test 8: Address persistence across connections

    conn = get_connection()

    try:

        row = conn.execute(
            """
            SELECT id, user_id, label, is_default
            FROM customer_addresses
            WHERE id = ?
            """,
            (home["id"],)
        ).fetchone()

        assert row["id"] == home["id"]
        assert row["user_id"] == user1
        assert row["label"] == "Home"
        assert row["is_default"] == 1

    finally:

        conn.close()

    passed += 1
    print("PASS 8: Database persistence verified")


    # Test 9: Partial address update

    updated = update_address(
        user1,
        home["id"],
        {
            "label": "Gym"
        }
    )

    assert updated["label"] == "Gym"
    assert updated["id"] == home["id"]

    passed += 1
    print("PASS 9: Partial address update successful")


    # Test 10: Unchanged fields preserved

    for field in [
        "user_id",
        "recipient_name",
        "phone",
        "address_line1",
        "address_line2",
        "landmark",
        "city",
        "state",
        "postal_code",
        "latitude",
        "longitude",
        "created_at",
        "is_default"
    ]:

        assert updated[field] == home[field]

    passed += 1
    print("PASS 10: Unchanged fields preserved")


    # Test 11: Multiple field update

    updated = update_address(
        user1,
        home["id"],
        {
            "label": "Home",
            "recipient_name": "Amit Kumar",
            "phone": "9123456789"
        }
    )

    assert updated["label"] == "Home"

    assert updated["recipient_name"] == (
        "Amit Kumar"
    )

    assert updated["phone"] == (
        "+919123456789"
    )

    passed += 1
    print("PASS 11: Multiple fields updated")


    # Test 12: Optional address fields cleared

    updated = update_address(
        user1,
        home["id"],
        {
            "address_line2": None,
            "landmark": None
        }
    )

    assert updated["address_line2"] == ""
    assert updated["landmark"] == ""

    passed += 1
    print("PASS 12: Optional fields cleared")


    # Test 13: Optional address fields restored

    updated = update_address(
        user1,
        home["id"],
        {
            "address_line2": "Green Park Colony",
            "landmark": "Near City Hospital"
        }
    )

    assert updated["address_line2"] == (
        "Green Park Colony"
    )

    assert updated["landmark"] == (
        "Near City Hospital"
    )

    passed += 1
    print("PASS 13: Optional fields restored")


    # Test 14: Supported delivery city

    assert updated["city"] == "Delhi"

    assert updated[
        "delivery_support"
    ]["supported"] is True

    passed += 1
    print("PASS 14: Supported city verified")


    # Test 15: Move address to unsupported city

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

    assert updated["city"] == "Hapur"

    assert updated[
        "delivery_support"
    ]["supported"] is False

    assert updated["is_default"] is True

    passed += 1
    print("PASS 15: Unsupported city saved")


    # Test 16: Unsupported address remains retrievable

    retrieved = get_address_by_id(
        user1,
        home["id"]
    )

    assert retrieved == updated

    passed += 1
    print("PASS 16: Unsupported address retrievable")


    # Test 17: Move address back to supported city

    updated = update_address(
        user1,
        home["id"],
        {
            "city": "Delhi",
            "state": "Delhi",
            "postal_code": "110001",
            "latitude": 28.6139,
            "longitude": 77.2090
        }
    )

    assert updated[
        "delivery_support"
    ]["supported"] is True

    passed += 1
    print("PASS 17: Supported city restored")


    # Test 18: Automatic default address selection

    assert updated["is_default"] is True

    assert get_address_by_id(
        user1,
        office["id"]
    )["is_default"] is False

    assert other["is_default"] is True

    passed += 1
    print("PASS 18: Automatic default flags verified")


    # Test 19: Persisted default address verification

    current_default = get_default_address(user1)

    assert current_default is not None

    assert current_default["id"] == home["id"]

    assert current_default["is_default"] is True

    assert current_default == updated

    assert get_default_address(user2) == other


    conn = get_connection()

    try:

        default_count = conn.execute(
            """
            SELECT COUNT(*)
            FROM customer_addresses
            WHERE user_id = ?
            AND is_default = 1
            """,
            (user1,)
        ).fetchone()[0]

        assert default_count == 1

    finally:

        conn.close()

    passed += 1
    print("PASS 19: Persisted default address verified")


    # Test 20: Default flag preserved during update

    updated = update_address(
        user1,
        home["id"],
        {
            "label": "Residence"
        }
    )

    assert updated["label"] == "Home"
    assert updated["is_default"] is True

    assert get_default_address(user1) == updated

    passed += 1
    print("PASS 20: Default flag preserved")


    # Test 21: Default address appears first

    result = get_addresses(user1)

    assert result["addresses"][0]["id"] == (
        home["id"]
    )

    assert result["addresses"][0][
        "is_default"
    ] is True

    assert sum(
        address["is_default"]
        for address in result["addresses"]
    ) == 1

    passed += 1
    print("PASS 21: Default address ordered first")


    # Test 22: Create customer profile fixture

    conn = get_connection()

    try:

        conn.execute(
            """
            INSERT INTO customer_profiles (
                user_id,
                diet,
                max_spice,
                preferred_budget
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                user1,
                "veg",
                2,
                300
            )
        )

        conn.commit()

        profile_before = dict(
            conn.execute(
                """
                SELECT *
                FROM customer_profiles
                WHERE user_id = ?
                """,
                (user1,)
            ).fetchone()
        )

    finally:

        conn.close()

    passed += 1
    print("PASS 22: Customer profile fixture created")


    # Test 23: Delete non-default address

    deleted = delete_address(
        user1,
        office["id"]
    )

    assert deleted["deleted"] is True
    assert deleted["was_default"] is False
    assert deleted["remaining_addresses"] == 1

    passed += 1
    print("PASS 23: Non-default address deleted")


    # Test 24: Deleted address cannot be retrieved

    assert expect_error(
        AddressNotFoundError,
        get_address_by_id,
        user1,
        office["id"]
    )

    passed += 1
    print("PASS 24: Deleted address unavailable")


    # Test 25: Default address remains unchanged

    assert get_address_by_id(
        user1,
        home["id"]
    )["is_default"] is True

    assert get_default_address(user1) == updated

    passed += 1
    print("PASS 25: Default address preserved")


    # Test 26: Create replacement address

    replacement = add_address(
        user1,
        create_address_input("College")
    )

    assert replacement["id"] != office["id"]
    assert replacement["is_default"] is False

    assert get_default_address(user1)["id"] == (
        home["id"]
    )

    passed += 1
    print("PASS 26: Replacement address created")


    # Test 27: Delete default address

    deleted = delete_address(
        user1,
        home["id"]
    )

    assert deleted["deleted"] is True
    assert deleted["was_default"] is True
    assert deleted["remaining_addresses"] == 1

    passed += 1
    print("PASS 27: Default address deleted")


    # Test 28: Automatic default replacement

    remaining = get_addresses(user1)

    assert remaining["total_addresses"] == 1

    assert remaining["addresses"][0]["id"] == (
        replacement["id"]
    )

    assert remaining["addresses"][0][
        "is_default"
    ] is True

    replacement_default = get_default_address(
        user1
    )

    assert replacement_default is not None

    assert replacement_default["id"] == (
        replacement["id"]
    )

    assert replacement_default["is_default"] is True

    assert replacement_default == (
        remaining["addresses"][0]
    )

    assert get_default_address(user2) == other

    passed += 1
    print("PASS 28: Automatic default replacement verified")


    # Test 29: Delete final remaining address

    deleted = delete_address(
        user1,
        replacement["id"]
    )

    assert deleted["deleted"] is True

    assert deleted["was_default"] is True

    assert deleted["remaining_addresses"] == 0

    assert get_default_address(user1) is None

    passed += 1
    print("PASS 29: Final address deleted")


    # Test 30: Address lifecycle returns to empty state

    result = get_addresses(user1)

    assert result["total_addresses"] == 0
    assert result["addresses"] == []

    assert get_default_address(user1) is None

    assert count_customer_addresses(user1) == 0

    passed += 1
    print("PASS 30: Empty address state restored")


    # Test 31: Customer account remains active

    conn = get_connection()

    try:

        row = conn.execute(
            """
            SELECT id, is_active
            FROM users
            WHERE id = ?
            """,
            (user1,)
        ).fetchone()

        assert row["id"] == user1
        assert row["is_active"] == 1

    finally:

        conn.close()

    passed += 1
    print("PASS 31: Customer account preserved")


    # Test 32: Customer profile remains unchanged

    conn = get_connection()

    try:

        profile_after = dict(
            conn.execute(
                """
                SELECT *
                FROM customer_profiles
                WHERE user_id = ?
                """,
                (user1,)
            ).fetchone()
        )

        assert profile_after == profile_before

    finally:

        conn.close()

    passed += 1
    print("PASS 32: Customer profile preserved")


    # Test 33: Other customer remains unaffected

    assert get_address_by_id(
        user2,
        other["id"]
    ) == other

    assert count_customer_addresses(user2) == 1

    assert get_default_address(user2) == other

    passed += 1
    print("PASS 33: Other customer unaffected")


    # Test 34: Concurrent address creation

    labels = [
        "Home",
        "Office",
        "College",
        "Gym"
    ]

    def create_concurrent_address(label):

        return add_address(
            user1,
            create_address_input(label)
        )


    with ThreadPoolExecutor(
        max_workers=4
    ) as executor:

        created_addresses = list(
            executor.map(
                create_concurrent_address,
                labels
            )
        )

    assert len(created_addresses) == 4

    assert sum(
        address["is_default"]
        for address in created_addresses
    ) == 1

    passed += 1
    print("PASS 34: Concurrent address creation successful")


    # Test 35: Concurrent identifiers are unique

    address_ids = {
        address["id"]
        for address in created_addresses
    }

    assert len(address_ids) == 4

    assert {
        address["label"]
        for address in created_addresses
    } == set(labels)

    passed += 1
    print("PASS 35: Concurrent identifiers unique")


    # Test 36: Concurrent addresses persisted

    result = get_addresses(user1)

    assert result["total_addresses"] == 4

    assert {
        address["id"]
        for address in result["addresses"]
    } == address_ids

    assert sum(
        address["is_default"]
        for address in result["addresses"]
    ) == 1

    concurrent_default = get_default_address(
        user1
    )

    assert concurrent_default is not None

    assert concurrent_default["id"] in address_ids

    assert concurrent_default["is_default"] is True

    assert concurrent_default == (
        result["addresses"][0]
    )

    assert concurrent_default["id"] == next(
        address["id"]
        for address in created_addresses
        if address["is_default"]
    )

    assert get_default_address(user2) == other

    passed += 1
    print("PASS 36: Concurrent addresses and unique default persisted")


    # Test 37: Delete temporary customer account

    conn = get_connection()

    try:

        conn.execute(
            """
            DELETE FROM users
            WHERE id = ?
            """,
            (user1,)
        )

        conn.commit()

    finally:

        conn.close()

    assert expect_error(
        CustomerNotFoundError,
        get_addresses,
        user1
    )

    assert expect_error(
        CustomerNotFoundError,
        get_default_address,
        user1
    )

    passed += 1
    print("PASS 37: Deleted customer access blocked")


    # Test 38: Cascading address cleanup

    assert count_customer_addresses(user1) == 0

    passed += 1
    print("PASS 38: Cascading address cleanup verified")


    # Test 39: Cascading profile cleanup

    conn = get_connection()

    try:

        count = conn.execute(
            """
            SELECT COUNT(*)
            FROM customer_profiles
            WHERE user_id = ?
            """,
            (user1,)
        ).fetchone()[0]

        assert count == 0

    finally:

        conn.close()

    passed += 1
    print("PASS 39: Cascading profile cleanup verified")


    # Test 40: Other customer survives cascade

    assert get_address_by_id(
        user2,
        other["id"]
    ) == other

    assert get_default_address(user2) == other

    passed += 1
    print("PASS 40: Other customer survives cascade")


    # Test 41: Database foreign key verification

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
    print("PASS 41: Foreign key verification successful")


    # Test 42: Temporary database integrity

    conn = get_connection()

    try:

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"


        duplicate_defaults = conn.execute(
            """
            SELECT user_id
            FROM customer_addresses
            WHERE is_default = 1
            GROUP BY user_id
            HAVING COUNT(*) > 1
            """
        ).fetchall()

        assert duplicate_defaults == []


        missing_defaults = conn.execute(
            """
            SELECT ca.user_id
            FROM customer_addresses ca
            INNER JOIN users u
                ON ca.user_id = u.id
            WHERE u.is_active = 1
            GROUP BY ca.user_id
            HAVING SUM(ca.is_default) = 0
            """
        ).fetchall()

        assert missing_defaults == []

    finally:

        conn.close()

    passed += 1
    print("PASS 42: Database integrity and default constraints verified")


    assert passed == 42

    return passed


# Run lifecycle tests in an isolated database

def run_tests():

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory(
        prefix="twiggy_address_lifecycle_"
    ) as temp_directory:

        temporary_db_path = (
            Path(temp_directory)
            / "address_lifecycle.db"
        )


        with patch.object(
            database,
            "DB_PATH",
            temporary_db_path
        ):

            create_users_table()

            create_customer_profile_tables()

            print(
                "\nIsolated lifecycle database created.\n"
            )

            passed = run_lifecycle_tests()


        # Test 43: Original database path restored

        assert database.DB_PATH == original_db_path

        passed += 1
        print("PASS 43: Original database path restored")


    # Test 44: Temporary database removed

    assert not temporary_db_path.exists()

    assert not Path(temp_directory).exists()

    passed += 1
    print("PASS 44: Temporary database removed")


    # Test 45: Original database unchanged

    final_hash = calculate_database_hash(
        original_db_path
    )

    assert original_hash == final_hash

    passed += 1
    print("PASS 45: Original database unchanged")


    assert passed == 45

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} ADDRESS LIFECYCLE TESTS PASSED"
    )

    print("=" * 60)


# Execute tests directly

if __name__ == "__main__":

    run_tests()