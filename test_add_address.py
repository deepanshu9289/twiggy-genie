from uuid import uuid4, UUID

from app.database import get_connection

from app.address_service import (
    add_address,
    CustomerNotFoundError,
    InactiveCustomerError
)

from test_complete_address import (
    create_sample_address
)


# Helper function for expected exceptions

def expect_error(error_type, function, *args):

    try:

        function(*args)

    except error_type:

        return True


    raise AssertionError(
        f"Expected {error_type.__name__}"
    )


# Create temporary test customers

def create_test_customer(user_id, active=1):

    conn = get_connection()


    try:

        conn.execute(

            """
            INSERT INTO users (
                id,
                full_name,
                email,
                password_hash,
                is_active
            )
            VALUES (?, ?, ?, ?, ?)
            """,

            (
                user_id,
                "Temporary Address Creation Customer",
                f"{user_id}@example.com",
                "temporary-test-placeholder",
                active
            )

        )

        conn.commit()


    finally:

        conn.close()


# Count addresses belonging to a customer

def count_customer_addresses(user_id):

    conn = get_connection()


    try:

        result = conn.execute(

            """
            SELECT COUNT(*)
            FROM customer_addresses
            WHERE user_id = ?
            """,

            (user_id,)

        ).fetchone()


        return result[0]


    finally:

        conn.close()


# Remove temporary test customers and addresses

def cleanup_test_customers(user_ids):

    conn = get_connection()


    try:

        for user_id in user_ids:

            conn.execute(

                """
                DELETE FROM users
                WHERE id = ?
                """,

                (user_id,)

            )


        conn.commit()


    finally:

        conn.close()


# Run automated address creation tests

def run_tests():

    passed = 0


    # Generate temporary customer identifiers

    user1 = str(uuid4())

    user2 = str(uuid4())

    inactive_user = str(uuid4())

    unknown_user = str(uuid4())


    try:

        # Create temporary customers

        create_test_customer(user1)

        create_test_customer(user2)

        create_test_customer(inactive_user, 0)


        # Test 1: Create valid delivery address

        address = add_address(

            user1,

            create_sample_address()

        )

        assert address["user_id"] == user1

        assert address["label"] == "Home"

        passed += 1

        print("PASS 1: Valid address created")


        # Test 2: Generated address UUID

        assert UUID(address["id"]).version == 4

        passed += 1

        print("PASS 2: Valid address UUID")


        # Test 3: Normalized recipient name

        assert address["recipient_name"] == "Rahul Kumar"

        passed += 1

        print("PASS 3: Recipient name normalized")


        # Test 4: Normalized phone number

        assert address["phone"] == "+919876543210"

        passed += 1

        print("PASS 4: Phone number normalized")


        # Test 5: Normalized address text

        assert address["address_line1"] == "Flat 203, Tower A"

        passed += 1

        print("PASS 5: Address text normalized")


        # Test 6: Normalized city and state

        assert address["city"] == "Delhi"

        assert address["state"] == "Delhi"

        passed += 1

        print("PASS 6: City and state normalized")


        # Test 7: Normalized postal code

        assert address["postal_code"] == "110001"

        assert isinstance(address["postal_code"], str)

        passed += 1

        print("PASS 7: Postal code normalized")


        # Test 8: Normalized coordinates

        assert address["latitude"] == 28.6139

        assert address["longitude"] == 77.209

        assert type(address["latitude"]) is float

        assert type(address["longitude"]) is float

        passed += 1

        print("PASS 8: Coordinates normalized")


        # Test 9: Automatic default address flag

        assert address["is_default"] is True

        passed += 1

        print("PASS 9: First address automatically selected as default")


        # Test 10: Automatic timestamps

        assert isinstance(address["created_at"], str)

        assert isinstance(address["updated_at"], str)

        assert address["created_at"]

        assert address["updated_at"]

        passed += 1

        print("PASS 10: Automatic timestamps")


        # Test 11: Supported delivery city

        assert address["delivery_support"][
            "supported"
        ] is True

        passed += 1

        print("PASS 11: Supported delivery city")


        # Test 12: Database persistence

        assert count_customer_addresses(user1) == 1

        conn = get_connection()


        try:

            row = conn.execute(

                """
                SELECT id, user_id, phone, city
                FROM customer_addresses
                WHERE id = ?
                AND user_id = ?
                """,

                (address["id"], user1)

            ).fetchone()


            assert row is not None

            assert row["id"] == address["id"]

            assert row["phone"] == address["phone"]

            assert row["city"] == address["city"]


        finally:

            conn.close()


        passed += 1

        print("PASS 12: Address persisted in database")


        # Test 13: Multiple addresses

        second_input = create_sample_address()

        second_input["label"] = "Office"

        second_address = add_address(
            user1,
            second_input
        )

        assert second_address["label"] == "Office"

        assert second_address["id"] != address["id"]

        assert second_address["is_default"] is False

        assert count_customer_addresses(user1) == 2

        passed += 1

        print("PASS 13: Multiple addresses created with correct default flag")


        # Test 14: Separate customer ownership

        other_address = add_address(

            user2,

            create_sample_address()

        )

        assert other_address["user_id"] == user2

        assert other_address["is_default"] is True

        assert count_customer_addresses(user1) == 2

        assert count_customer_addresses(user2) == 1

        passed += 1

        print("PASS 14: Separate customer ownership and independent default")


        # Test 15: Optional address fields

        optional_input = create_sample_address()

        del optional_input["address_line2"]

        del optional_input["landmark"]

        optional_address = add_address(
            user1,
            optional_input
        )

        assert optional_address["address_line2"] == ""

        assert optional_address["landmark"] == ""

        passed += 1

        print("PASS 15: Optional fields handled")


        # Test 16: Unsupported delivery city

        unsupported_input = create_sample_address()

        unsupported_input["city"] = "Hapur"

        unsupported_input["state"] = "UP"

        unsupported_input["postal_code"] = "245101"

        unsupported_input["latitude"] = 28.7306

        unsupported_input["longitude"] = 77.7759

        unsupported_address = add_address(

            user1,

            unsupported_input

        )

        assert unsupported_address["city"] == "Hapur"

        assert unsupported_address["delivery_support"][
            "supported"
        ] is False

        passed += 1

        print("PASS 16: Unsupported city address saved")


        # Test 17: Unknown customer rejected

        assert expect_error(

            CustomerNotFoundError,

            add_address,

            unknown_user,

            create_sample_address()

        )

        assert count_customer_addresses(unknown_user) == 0

        passed += 1

        print("PASS 17: Unknown customer rejected")


        # Test 18: Inactive customer rejected

        assert expect_error(

            InactiveCustomerError,

            add_address,

            inactive_user,

            create_sample_address()

        )

        assert count_customer_addresses(inactive_user) == 0

        passed += 1

        print("PASS 18: Inactive customer rejected")


        # Test 19: Invalid customer identifier

        assert expect_error(

            ValueError,

            add_address,

            "invalid-customer",

            create_sample_address()

        )

        passed += 1

        print("PASS 19: Invalid customer ID rejected")


        # Record current customer address count

        count_before = count_customer_addresses(user1)


        # Test 20: Invalid phone number

        invalid_input = create_sample_address()

        invalid_input["phone"] = "12345"

        assert expect_error(

            ValueError,

            add_address,

            user1,

            invalid_input

        )

        passed += 1

        print("PASS 20: Invalid phone rejected")


        # Test 21: Invalid postal code

        invalid_input = create_sample_address()

        invalid_input["postal_code"] = "012345"

        assert expect_error(

            ValueError,

            add_address,

            user1,

            invalid_input

        )

        passed += 1

        print("PASS 21: Invalid postal code rejected")


        # Test 22: Invalid coordinates

        invalid_input = create_sample_address()

        invalid_input["latitude"] = 100

        assert expect_error(

            ValueError,

            add_address,

            user1,

            invalid_input

        )

        passed += 1

        print("PASS 22: Invalid coordinates rejected")


        # Test 23: Missing required field

        invalid_input = create_sample_address()

        del invalid_input["city"]

        assert expect_error(

            ValueError,

            add_address,

            user1,

            invalid_input

        )

        passed += 1

        print("PASS 23: Missing required field rejected")


        # Test 24: Unauthorized field injection

        for field, value in [

            ("user_id", user2),

            ("id", str(uuid4())),

            ("is_default", True),

            ("created_at", "2026-01-01"),

            ("updated_at", "2026-01-01")

        ]:

            invalid_input = create_sample_address()

            invalid_input[field] = value

            assert expect_error(

                ValueError,

                add_address,

                user1,

                invalid_input

            )


        passed += 1

        print("PASS 24: Unauthorized fields rejected")


        # Test 25: Failed validation creates no records

        assert count_customer_addresses(
            user1
        ) == count_before

        passed += 1

        print("PASS 25: Failed validation creates no records")


        # Test 26: Sensitive fields excluded

        assert "password" not in address

        assert "password_hash" not in address

        assert "access_token" not in address

        passed += 1

        print("PASS 26: Sensitive fields excluded")


        # Test 27: Original input remains unchanged

        original_input = create_sample_address()

        original_copy = original_input.copy()

        add_address(
            user1,
            original_input
        )

        assert original_input == original_copy

        passed += 1

        print("PASS 27: Original input unchanged")


        # Test 28: Correct final address counts

        assert count_customer_addresses(user1) == 5

        assert count_customer_addresses(user2) == 1

        assert count_customer_addresses(inactive_user) == 0

        passed += 1

        print("PASS 28: Correct final address counts")


        # Verify total test groups

        assert passed == 28


    finally:

        # Delete only temporary test customers

        cleanup_test_customers(

            [
                user1,
                user2,
                inactive_user
            ]

        )

        print("\nTemporary test customers removed.")


    # Test 29: Cascading address cleanup

    assert count_customer_addresses(user1) == 0

    assert count_customer_addresses(user2) == 0

    assert count_customer_addresses(inactive_user) == 0

    passed += 1

    print("PASS 29: Cascading address cleanup")


    # Verify final test count

    assert passed == 29


    # Display final test result

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} ADD ADDRESS TESTS PASSED"
    )

    print("=" * 60)


# Run tests directly

if __name__ == "__main__":

    run_tests()