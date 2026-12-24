from uuid import uuid4, UUID

from app.database import get_connection

from app.address_service import (
    ADDRESS_DATABASE_FIELDS,
    ADDRESS_EDITABLE_FIELDS,
    CustomerNotFoundError,
    InactiveCustomerError,
    AddressNotFoundError,
    generate_address_id,
    normalize_user_id,
    normalize_address_id,
    ensure_active_customer,
    get_owned_address_row,
    serialize_address,
    enrich_address_with_delivery_support
)


# Verify expected exceptions

def expect_error(error_type, function, *args):

    try:

        function(*args)

    except error_type:

        return True


    raise AssertionError(
        f"Expected {error_type.__name__}"
    )


# Run address service foundation tests

def run_tests():

    conn = get_connection()

    passed = 0


    try:

        # Start temporary database transaction

        conn.execute("BEGIN")


        # Create temporary customer identifiers

        user1 = str(uuid4())

        user2 = str(uuid4())

        inactive_user = str(uuid4())

        unknown_user = str(uuid4())


        # Create temporary customer accounts

        for user_id, active in [

            (user1, 1),

            (user2, 1),

            (inactive_user, 0)

        ]:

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
                    "Temporary Test Customer",
                    f"{user_id}@example.com",
                    "temporary-test-placeholder",
                    active
                )

            )


        # Test 1: Database field configuration

        fields = {

            row["name"]

            for row in conn.execute(
                "PRAGMA table_info(customer_addresses)"
            )

        }

        assert fields == set(
            ADDRESS_DATABASE_FIELDS
        )

        assert len(ADDRESS_EDITABLE_FIELDS) == 11

        passed += 1

        print("PASS 1: Database field configuration")


        # Test 2: UUID generation

        address_id = generate_address_id()

        assert UUID(address_id).version == 4

        passed += 1

        print("PASS 2: UUID generation")


        # Test 3: UUID uniqueness

        generated_ids = {

            generate_address_id()

            for _ in range(1000)

        }

        assert len(generated_ids) == 1000

        passed += 1

        print("PASS 3: UUID uniqueness")


        # Test 4: Customer ID normalization

        assert normalize_user_id(
            user1.upper()
        ) == user1

        passed += 1

        print("PASS 4: Customer ID normalization")


        # Test 5: Address ID normalization

        assert normalize_address_id(
            f"  {address_id}  "
        ) == address_id

        passed += 1

        print("PASS 5: Address ID normalization")


        # Test 6: Invalid identifiers

        for value in [

            None,
            True,
            123,
            "",
            "invalid",
            [],
            {}

        ]:

            assert expect_error(

                ValueError,

                normalize_address_id,

                value

            )

        passed += 1

        print("PASS 6: Invalid identifiers rejected")


        # Test 7: Active customer verification

        assert ensure_active_customer(

            conn,

            user1

        ) == user1

        passed += 1

        print("PASS 7: Active customer verified")


        # Test 8: Unknown customer rejection

        assert expect_error(

            CustomerNotFoundError,

            ensure_active_customer,

            conn,

            unknown_user

        )

        passed += 1

        print("PASS 8: Unknown customer rejected")


        # Test 9: Inactive customer rejection

        assert expect_error(

            InactiveCustomerError,

            ensure_active_customer,

            conn,

            inactive_user

        )

        passed += 1

        print("PASS 9: Inactive customer rejected")


        # Insert temporary customer address

        conn.execute(

            """
            INSERT INTO customer_addresses (
                id,
                user_id,
                label,
                recipient_name,
                phone,
                address_line1,
                address_line2,
                landmark,
                city,
                state,
                postal_code,
                latitude,
                longitude,
                is_default
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?
            )
            """,

            (
                address_id,
                user1,
                "Home",
                "Test Customer",
                "+919876543210",
                "Flat 203, Test Tower",
                "Test Colony",
                "Near Test Hospital",
                "Delhi",
                "Delhi",
                "110001",
                28.6139,
                77.2090,
                1
            )

        )


        # Test 10: Address owner can retrieve address

        row = get_owned_address_row(

            conn,

            user1,

            address_id

        )

        assert row["id"] == address_id

        assert row["user_id"] == user1

        passed += 1

        print("PASS 10: Owner address access")


        # Test 11: Other customer cannot retrieve address

        assert expect_error(

            AddressNotFoundError,

            get_owned_address_row,

            conn,

            user2,

            address_id

        )

        passed += 1

        print("PASS 11: Unauthorized access rejected")


        # Test 12: Missing address rejection

        assert expect_error(

            AddressNotFoundError,

            get_owned_address_row,

            conn,

            user1,

            str(uuid4())

        )

        passed += 1

        print("PASS 12: Missing address rejected")


        # Test 13: Address serialization

        address = serialize_address(row)

        assert isinstance(address, dict)

        assert len(address) == 16

        assert address["id"] == address_id

        assert address["user_id"] == user1

        passed += 1

        print("PASS 13: Address serialization")


        # Test 14: Serialized data types

        assert address["is_default"] is True

        assert type(address["latitude"]) is float

        assert type(address["longitude"]) is float

        assert isinstance(address["postal_code"], str)

        passed += 1

        print("PASS 14: Serialized data types")


        # Test 15: Sensitive fields excluded

        assert "password" not in address

        assert "password_hash" not in address

        passed += 1

        print("PASS 15: Sensitive fields excluded")


        # Test 16: Missing row serialization

        assert expect_error(

            AddressNotFoundError,

            serialize_address,

            None

        )

        passed += 1

        print("PASS 16: Missing row rejected")


        # Test 17: Supported delivery city metadata

        enriched = enrich_address_with_delivery_support(
            address
        )

        assert enriched["delivery_support"][
            "supported"
        ] is True

        passed += 1

        print("PASS 17: Supported delivery metadata")


        # Test 18: Unsupported delivery city metadata

        unsupported_address = address.copy()

        unsupported_address["city"] = "Hapur"

        unsupported_address["state"] = "Uttar Pradesh"

        enriched = enrich_address_with_delivery_support(
            unsupported_address
        )

        assert enriched["delivery_support"][
            "supported"
        ] is False

        passed += 1

        print("PASS 18: Unsupported delivery metadata")


        # Test 19: Original address remains unchanged

        assert "delivery_support" not in address

        passed += 1

        print("PASS 19: Original address unchanged")


        # Test 20: Invalid address identifier rejected

        assert expect_error(

            ValueError,

            get_owned_address_row,

            conn,

            user1,

            "invalid-address-id"

        )

        passed += 1

        print("PASS 20: Invalid address ID rejected")


        # Test 21: Inactive customer address access

        assert expect_error(

            InactiveCustomerError,

            get_owned_address_row,

            conn,

            inactive_user,

            address_id

        )

        passed += 1

        print("PASS 21: Inactive customer access rejected")


        # Test 22: Unknown customer address access

        assert expect_error(

            CustomerNotFoundError,

            get_owned_address_row,

            conn,

            unknown_user,

            address_id

        )

        passed += 1

        print("PASS 22: Unknown customer access rejected")


        # Verify total test groups

        assert passed == 22


    finally:

        # Remove all temporary database changes

        conn.rollback()

        conn.close()

        print("\nTemporary database changes rolled back.")


    # Display final test result

    print("=" * 60)

    print(
        f"ALL {passed} ADDRESS SERVICE "
        "FOUNDATION TESTS PASSED"
    )

    print("=" * 60)


# Run tests directly

if __name__ == "__main__":

    run_tests()