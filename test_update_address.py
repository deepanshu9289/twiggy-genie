from uuid import uuid4

from unittest.mock import patch

from app.database import get_connection

from app.address_validation import (
    validate_address_update_structure,
    merge_address_updates
)

from app.address_service import (
    add_address,
    get_addresses,
    get_address_by_id,
    update_address,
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
    count_customer_addresses,
    cleanup_test_customers
)


# Run automated address update tests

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


        # Create temporary customer addresses

        original = add_address(

            user1,

            create_sample_address()

        )

        address_id = original["id"]


        other_address = add_address(

            user2,

            create_sample_address()

        )


        # Test 1: Valid update structure

        assert validate_address_update_structure(

            {"label": "Office"}

        ) is True

        passed += 1

        print("PASS 1: Valid update structure")


        # Test 2: Empty updates rejected

        assert expect_error(

            ValueError,

            validate_address_update_structure,

            {}

        )

        passed += 1

        print("PASS 2: Empty updates rejected")


        # Test 3: Invalid update data types

        for value in [

            None,
            True,
            123,
            "",
            [],
            "Office"

        ]:

            assert expect_error(

                ValueError,

                validate_address_update_structure,

                value

            )

        passed += 1

        print("PASS 3: Invalid update types rejected")


        # Test 4: Invalid field names

        assert expect_error(

            ValueError,

            validate_address_update_structure,

            {123: "Office"}

        )

        passed += 1

        print("PASS 4: Invalid field names rejected")


        # Test 5: Unknown fields rejected

        assert expect_error(

            ValueError,

            validate_address_update_structure,

            {"country": "India"}

        )

        passed += 1

        print("PASS 5: Unknown fields rejected")


        # Test 6: Protected fields rejected

        for field in [

            "id",
            "user_id",
            "is_default",
            "created_at",
            "updated_at"

        ]:

            assert expect_error(

                ValueError,

                update_address,

                user1,

                address_id,

                {field: "invalid"}

            )

        passed += 1

        print("PASS 6: Protected fields rejected")


        # Test 7: Merge preserves existing fields

        merged = merge_address_updates(

            original,

            {"label": "Office"}

        )

        assert merged["label"] == "Office"

        assert merged["phone"] == original["phone"]

        assert merged["city"] == original["city"]

        passed += 1

        print("PASS 7: Existing fields preserved")


        # Test 8: Merge does not modify original input

        assert original["label"] == "Home"

        passed += 1

        print("PASS 8: Original input preserved")


        # Test 9: Update single address field

        result = update_address(

            user1,

            address_id,

            {"label": "work"}

        )

        assert result["label"] == "Office"

        passed += 1

        print("PASS 9: Single field updated")


        # Test 10: Update multiple fields

        result = update_address(

            user1,

            address_id,

            {
                "recipient_name": "  Amit   Kumar  ",
                "phone": "91234 56789"
            }

        )

        assert result["recipient_name"] == "Amit Kumar"

        assert result["phone"] == "+919123456789"

        passed += 1

        print("PASS 10: Multiple fields updated")


        # Test 11: Address ID preserved

        assert result["id"] == address_id

        passed += 1

        print("PASS 11: Address ID preserved")


        # Test 12: Customer ownership preserved

        assert result["user_id"] == user1

        passed += 1

        print("PASS 12: Customer ownership preserved")


        # Test 13: Creation timestamp preserved

        assert result["created_at"] == (
            original["created_at"]
        )

        passed += 1

        print("PASS 13: Creation timestamp preserved")


        # Test 14: Unchanged address fields preserved

        assert result["address_line1"] == (
            original["address_line1"]
        )

        assert result["city"] == original["city"]

        assert result["postal_code"] == (
            original["postal_code"]
        )

        passed += 1

        print("PASS 14: Unchanged fields preserved")


        # Test 15: Database persistence

        retrieved = get_address_by_id(

            user1,

            address_id

        )

        assert retrieved == result

        passed += 1

        print("PASS 15: Updated address persisted")


        # Test 16: Clear optional address fields

        result = update_address(

            user1,

            address_id,

            {
                "address_line2": "",
                "landmark": None
            }

        )

        assert result["address_line2"] == ""

        assert result["landmark"] == ""

        passed += 1

        print("PASS 16: Optional fields cleared")


        # Test 17: Restore optional address fields

        result = update_address(

            user1,

            address_id,

            {
                "address_line2": "Green Park Colony",
                "landmark": "Near City Hospital"
            }

        )

        assert result["address_line2"] == (
            "Green Park Colony"
        )

        assert result["landmark"] == (
            "Near City Hospital"
        )

        passed += 1

        print("PASS 17: Optional fields restored")


        # Test 18: Update address text

        result = update_address(

            user1,

            address_id,

            {
                "address_line1": "  Flat   501, Tower B  "
            }

        )

        assert result["address_line1"] == (
            "Flat 501, Tower B"
        )

        passed += 1

        print("PASS 18: Address text normalized")


        # Test 19: Update complete location

        result = update_address(

            user1,

            address_id,

            {
                "address_line1": "Flat 101, MG Road",
                "address_line2": "",
                "landmark": "",
                "city": "Bangalore",
                "state": "KA",
                "postal_code": "560001",
                "latitude": "12.9716",
                "longitude": "77.5946"
            }

        )

        assert result["city"] == "Bengaluru"

        assert result["state"] == "Karnataka"

        assert result["postal_code"] == "560001"

        assert result["latitude"] == 12.9716

        assert result["longitude"] == 77.5946

        passed += 1

        print("PASS 19: Complete location updated")


        # Test 20: Supported delivery metadata

        assert result["delivery_support"][
            "supported"
        ] is True

        passed += 1

        print("PASS 20: Supported delivery metadata")


        # Test 21: Update to unsupported delivery city

        result = update_address(

            user1,

            address_id,

            {
                "address_line1": "House 101, Test Colony",
                "city": "Hapur",
                "state": "UP",
                "postal_code": "245101",
                "latitude": 28.7306,
                "longitude": 77.7759
            }

        )

        assert result["city"] == "Hapur"

        assert result["delivery_support"][
            "supported"
        ] is False

        passed += 1

        print("PASS 21: Unsupported city update")


        # Test 22: Complete address replacement

        result = update_address(

            user1,

            address_id,

            create_sample_address()

        )

        assert result["label"] == "Home"

        assert result["city"] == "Delhi"

        assert result["phone"] == "+919876543210"

        passed += 1

        print("PASS 22: Complete address replacement")


        # Prepare deterministic timestamp and default flag

        conn = get_connection()


        try:

            conn.execute(

                """
                UPDATE customer_addresses
                SET
                    updated_at = ?,
                    is_default = 1
                WHERE id = ?
                AND user_id = ?
                """,

                (
                    "2000-01-01 00:00:00",
                    address_id,
                    user1
                )

            )

            conn.commit()


        finally:

            conn.close()


        # Test 23: Updated timestamp changes

        result = update_address(

            user1,

            address_id,

            {"label": "Office"}

        )

        assert result["updated_at"] > (
            "2000-01-01 00:00:00"
        )

        passed += 1

        print("PASS 23: Updated timestamp changed")


        # Test 24: Default address flag preserved

        assert result["is_default"] is True

        passed += 1

        print("PASS 24: Default flag preserved")


        # Save address state before invalid updates

        before = get_address_by_id(

            user1,

            address_id

        )


        # Test 25: Invalid phone number

        assert expect_error(

            ValueError,

            update_address,

            user1,

            address_id,

            {"phone": "12345"}

        )

        passed += 1

        print("PASS 25: Invalid phone rejected")


        # Test 26: Invalid postal code

        assert expect_error(

            ValueError,

            update_address,

            user1,

            address_id,

            {"postal_code": "012345"}

        )

        passed += 1

        print("PASS 26: Invalid postal code rejected")


        # Test 27: Invalid coordinates

        for updates in [

            {"latitude": 100},

            {"longitude": 200},

            {"latitude": float("nan")},

            {"longitude": True}

        ]:

            assert expect_error(

                ValueError,

                update_address,

                user1,

                address_id,

                updates

            )

        passed += 1

        print("PASS 27: Invalid coordinates rejected")


        # Test 28: Invalid city-state combination

        assert expect_error(

            ValueError,

            update_address,

            user1,

            address_id,

            {"city": "Mumbai"}

        )

        passed += 1

        print("PASS 28: Invalid city-state rejected")


        # Test 29: Required fields cannot be removed

        for field in [

            "label",
            "recipient_name",
            "phone",
            "address_line1",
            "city",
            "state",
            "postal_code",
            "latitude",
            "longitude"

        ]:

            assert expect_error(

                ValueError,

                update_address,

                user1,

                address_id,

                {field: None}

            )

        passed += 1

        print("PASS 29: Required fields protected")


        # Test 30: Invalid updates preserve original address

        after = get_address_by_id(

            user1,

            address_id

        )

        assert before == after

        passed += 1

        print("PASS 30: Failed validation preserves address")


        # Test 31: Cross-customer update rejected

        assert expect_error(

            AddressNotFoundError,

            update_address,

            user1,

            other_address["id"],

            {"label": "Office"}

        )

        passed += 1

        print("PASS 31: Cross-customer update rejected")


        # Test 32: Other customer's address unchanged

        assert get_address_by_id(

            user2,

            other_address["id"]

        ) == other_address

        passed += 1

        print("PASS 32: Other customer address protected")


        # Test 33: Missing address rejected

        assert expect_error(

            AddressNotFoundError,

            update_address,

            user1,

            str(uuid4()),

            {"label": "Office"}

        )

        passed += 1

        print("PASS 33: Missing address rejected")


        # Test 34: Unknown customer rejected

        assert expect_error(

            CustomerNotFoundError,

            update_address,

            unknown_user,

            address_id,

            {"label": "Office"}

        )

        passed += 1

        print("PASS 34: Unknown customer rejected")


        # Test 35: Inactive customer rejected

        assert expect_error(

            InactiveCustomerError,

            update_address,

            inactive_user,

            address_id,

            {"label": "Office"}

        )

        passed += 1

        print("PASS 35: Inactive customer rejected")


        # Test 36: Invalid identifiers rejected

        for invalid_id in [

            None,
            True,
            123,
            "",
            "invalid-id",
            "' OR 1=1 --"

        ]:

            assert expect_error(

                ValueError,

                update_address,

                invalid_id,

                address_id,

                {"label": "Office"}

            )

            assert expect_error(

                ValueError,

                update_address,

                user1,

                invalid_id,

                {"label": "Office"}

            )

        passed += 1

        print("PASS 36: Invalid identifiers rejected")


        # Test 37: Empty update rejected by service

        assert expect_error(

            ValueError,

            update_address,

            user1,

            address_id,

            {}

        )

        passed += 1

        print("PASS 37: Empty service update rejected")


        # Test 38: Original update dictionary unchanged

        updates = {

            "label": "ghar",

            "recipient_name": "  Rahul   Kumar  "

        }

        original_updates = updates.copy()


        result = update_address(

            user1,

            address_id,

            updates

        )

        assert updates == original_updates

        assert result["label"] == "Home"

        passed += 1

        print("PASS 38: Update input unchanged")


        # Test 39: Sensitive information excluded

        assert "password" not in result

        assert "password_hash" not in result

        assert "access_token" not in result

        passed += 1

        print("PASS 39: Sensitive fields excluded")


        # Test 40: Address listing consistency

        addresses = get_addresses(user1)

        assert addresses["total_addresses"] == 1

        assert addresses["addresses"][0] == result

        passed += 1

        print("PASS 40: Address listing consistency")


        # Test 41: Rollback after simulated failure

        before_failure = get_address_by_id(

            user1,

            address_id

        )


        with patch(

            "app.address_service.enrich_address_with_delivery_support",

            side_effect=RuntimeError(
                "Simulated post-update failure"
            )

        ):

            assert expect_error(

                RuntimeError,

                update_address,

                user1,

                address_id,

                {"label": "Gym"}

            )


        after_failure = get_address_by_id(

            user1,

            address_id

        )

        assert before_failure == after_failure

        passed += 1

        print("PASS 41: Transaction rollback verified")


        # Test 42: Simulated SQLite failure

        import sqlite3


        with patch(

            "app.address_service.enrich_address_with_delivery_support",

            side_effect=sqlite3.OperationalError(
                "Simulated database failure"
            )

        ):

            assert expect_error(

                AddressDatabaseError,

                update_address,

                user1,

                address_id,

                {"label": "College"}

            )


        assert get_address_by_id(

            user1,

            address_id

        ) == before_failure

        passed += 1

        print("PASS 42: Database error rollback verified")


        # Test 43: Database remains usable after failure

        result = update_address(

            user1,

            address_id,

            {"label": "Home"}

        )

        assert result["label"] == "Home"

        passed += 1

        print("PASS 43: Database usable after rollback")


        # Test 44: Address counts preserved

        assert count_customer_addresses(user1) == 1

        assert count_customer_addresses(user2) == 1

        assert count_customer_addresses(
            inactive_user
        ) == 0

        passed += 1

        print("PASS 44: Address counts preserved")


        # Verify completed test groups

        assert passed == 44


    finally:

        # Remove only temporary test customers

        cleanup_test_customers(

            [
                user1,
                user2,
                inactive_user
            ]

        )

        print("\nTemporary test customers removed.")


    # Test 45: Cascading address cleanup

    for user_id in [

        user1,
        user2,
        inactive_user

    ]:

        assert count_customer_addresses(
            user_id
        ) == 0


    passed += 1

    print("PASS 45: Cascading address cleanup")


    # Verify final test count

    assert passed == 45


    # Display final test result

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} UPDATE ADDRESS TESTS PASSED"
    )

    print("=" * 60)


# Run tests directly

if __name__ == "__main__":

    run_tests()