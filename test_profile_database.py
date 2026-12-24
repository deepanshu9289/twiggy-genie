import sqlite3

from uuid import uuid4

from app.database import get_connection


conn = get_connection()

user_id = str(uuid4())

test_email = f"profile-test-{uuid4().hex}@example.com"


def expect_integrity_error(query, parameters):

    try:

        conn.execute(query, parameters)

    except sqlite3.IntegrityError:

        return

    raise AssertionError(
        "Expected database constraint violation."
    )


def insert_address(
    address_id,
    owner_id,
    is_default=0,
    latitude=28.6139,
    longitude=77.2090
):

    conn.execute(
        """
        INSERT INTO customer_addresses (
            id,
            user_id,
            label,
            recipient_name,
            phone,
            address_line1,
            city,
            state,
            postal_code,
            latitude,
            longitude,
            is_default
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            address_id,
            owner_id,
            "Home",
            "Test Customer",
            "9999999999",
            "Test Address",
            "Delhi",
            "Delhi",
            "110001",
            latitude,
            longitude,
            is_default
        )
    )


try:

    # Create temporary test customer

    conn.execute("BEGIN")

    conn.execute(
        """
        INSERT INTO users (
            id,
            full_name,
            email,
            password_hash
        )
        VALUES (?, ?, ?, ?)
        """,
        (
            user_id,
            "Profile Test Customer",
            test_email,
            "temporary-test-placeholder"
        )
    )


    # Test 1: Create customer profile

    conn.execute(
        """
        INSERT INTO customer_profiles (user_id)
        VALUES (?)
        """,
        (user_id,)
    )

    profile = conn.execute(
        """
        SELECT *
        FROM customer_profiles
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()

    assert profile is not None

    print("Test 1: Customer profile creation - PASSED")


    # Test 2: Verify default preferences

    assert profile["diet"] == ""

    assert profile["allergens"] == "[]"

    assert profile["jain_only"] == 0

    assert profile["max_spice"] == 5

    assert profile["preferred_budget"] is None

    assert profile["min_rating"] == 0

    print("Test 2: Default preferences - PASSED")


    # Test 3: Prevent duplicate profiles

    expect_integrity_error(
        """
        INSERT INTO customer_profiles (user_id)
        VALUES (?)
        """,
        (user_id,)
    )

    print("Test 3: Duplicate profile prevention - PASSED")


    # Test 4: Reject invalid diet

    expect_integrity_error(
        """
        UPDATE customer_profiles
        SET diet = ?
        WHERE user_id = ?
        """,
        ("invalid_diet", user_id)
    )

    print("Test 4: Invalid diet rejection - PASSED")


    # Test 5: Reject invalid Jain preference

    expect_integrity_error(
        """
        UPDATE customer_profiles
        SET jain_only = ?
        WHERE user_id = ?
        """,
        (2, user_id)
    )

    print("Test 5: Invalid Jain preference - PASSED")


    # Test 6: Reject invalid spice level

    expect_integrity_error(
        """
        UPDATE customer_profiles
        SET max_spice = ?
        WHERE user_id = ?
        """,
        (10, user_id)
    )

    print("Test 6: Invalid spice level - PASSED")


    # Test 7: Reject negative budget

    expect_integrity_error(
        """
        UPDATE customer_profiles
        SET preferred_budget = ?
        WHERE user_id = ?
        """,
        (-100, user_id)
    )

    print("Test 7: Invalid budget rejection - PASSED")


    # Test 8: Reject invalid rating

    expect_integrity_error(
        """
        UPDATE customer_profiles
        SET min_rating = ?
        WHERE user_id = ?
        """,
        (6, user_id)
    )

    print("Test 8: Invalid rating rejection - PASSED")


    # Test 9: Reject nonexistent customer

    expect_integrity_error(
        """
        INSERT INTO customer_profiles (user_id)
        VALUES (?)
        """,
        (str(uuid4()),)
    )

    print("Test 9: Foreign key validation - PASSED")


    # Test 10: Create delivery address

    first_address_id = str(uuid4())

    insert_address(
        first_address_id,
        user_id,
        is_default=1
    )

    print("Test 10: Delivery address creation - PASSED")


    # Test 11: Allow multiple addresses

    second_address_id = str(uuid4())

    insert_address(
        second_address_id,
        user_id,
        is_default=0
    )

    address_count = conn.execute(
        """
        SELECT COUNT(*)
        FROM customer_addresses
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()[0]

    assert address_count == 2

    print("Test 11: Multiple addresses - PASSED")


    # Test 12: Prevent multiple default addresses

    expect_integrity_error(
        """
        UPDATE customer_addresses
        SET is_default = 1
        WHERE id = ?
        """,
        (second_address_id,)
    )

    print("Test 12: Duplicate default prevention - PASSED")


    # Test 13: Reject invalid latitude

    expect_integrity_error(
        """
        UPDATE customer_addresses
        SET latitude = ?
        WHERE id = ?
        """,
        (100, first_address_id)
    )

    print("Test 13: Invalid latitude rejection - PASSED")


    # Test 14: Reject invalid longitude

    expect_integrity_error(
        """
        UPDATE customer_addresses
        SET longitude = ?
        WHERE id = ?
        """,
        (200, first_address_id)
    )

    print("Test 14: Invalid longitude rejection - PASSED")


    # Test 15: Verify cascade deletion

    conn.execute(
        "DELETE FROM users WHERE id = ?",
        (user_id,)
    )

    profile_count = conn.execute(
        """
        SELECT COUNT(*)
        FROM customer_profiles
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()[0]

    address_count = conn.execute(
        """
        SELECT COUNT(*)
        FROM customer_addresses
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()[0]

    assert profile_count == 0

    assert address_count == 0

    print("Test 15: Cascade deletion - PASSED")


    print("\nALL 15 PROFILE DATABASE TESTS PASSED")


finally:

    conn.rollback()

    conn.close()

    print("Temporary test data rolled back successfully.")