from uuid import uuid4

from app.address_service import (
    ADDRESS_DATABASE_FIELDS,
    add_address,
    get_addresses,
    get_address_by_id,
    set_default_address,
    CustomerNotFoundError,
    InactiveCustomerError,
    AddressNotFoundError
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


# Run individual address retrieval tests

def run_tests():

    passed = 0


    # Generate temporary customer identifiers

    user1 = str(uuid4())

    user2 = str(uuid4())

    inactive_user = str(uuid4())

    unknown_user = str(uuid4())

    empty_user = str(uuid4())


    try:

        # Create temporary customers

        create_test_customer(user1)

        create_test_customer(user2)

        create_test_customer(inactive_user, 0)

        create_test_customer(empty_user)


        # Create Home address

        home_input = create_sample_address()

        home_input["label"] = "Home"

        home_address = add_address(
            user1,
            home_input
        )


        # Create Office address

        office_input = create_sample_address()

        office_input["label"] = "Office"

        office_address = add_address(
            user1,
            office_input
        )


        # Create another customer's address

        other_customer_address = add_address(
            user2,
            create_sample_address()
        )


        # Create unsupported city address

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


        # Test 1: Retrieve valid individual address

        result = get_address_by_id(
            user1,
            home_address["id"]
        )

        assert result["id"] == home_address["id"]

        passed += 1

        print("PASS 1: Individual address retrieved")


        # Test 2: Correct customer ownership

        assert result["user_id"] == user1

        passed += 1

        print("PASS 2: Correct customer ownership")


        # Test 3: Correct address label

        assert result["label"] == "Home"

        passed += 1

        print("PASS 3: Correct address label")


        # Test 4: Complete response matches created address

        assert result == home_address

        passed += 1

        print("PASS 4: Complete address data matches")


        # Test 5: Correct response structure

        expected_fields = set(
            ADDRESS_DATABASE_FIELDS
        )

        expected_fields.add("delivery_support")

        assert set(result.keys()) == expected_fields

        assert len(result) == 17

        passed += 1

        print("PASS 5: Correct response structure")


        # Test 6: Recipient information

        assert result["recipient_name"] == "Rahul Kumar"

        assert result["phone"] == "+919876543210"

        passed += 1

        print("PASS 6: Recipient information")


        # Test 7: Complete address text

        assert result["address_line1"] == (
            "Flat 203, Tower A"
        )

        assert result["address_line2"] == (
            "Green Park Colony"
        )

        assert result["landmark"] == (
            "Near City Hospital"
        )

        passed += 1

        print("PASS 7: Complete address text")


        # Test 8: City and state information

        assert result["city"] == "Delhi"

        assert result["state"] == "Delhi"

        passed += 1

        print("PASS 8: City and state information")


        # Test 9: Postal code information

        assert result["postal_code"] == "110001"

        assert isinstance(result["postal_code"], str)

        passed += 1

        print("PASS 9: Postal code information")


        # Test 10: Coordinate values and types

        assert result["latitude"] == 28.6139

        assert result["longitude"] == 77.209

        assert type(result["latitude"]) is float

        assert type(result["longitude"]) is float

        passed += 1

        print("PASS 10: Coordinate values and types")


        # Test 11: Automatic default address flag

        assert result["is_default"] is True

        passed += 1

        print("PASS 11: Automatic default address flag")


        # Test 12: Timestamp information

        assert result["created_at"] == (
            home_address["created_at"]
        )

        assert result["updated_at"] == (
            home_address["updated_at"]
        )

        passed += 1

        print("PASS 12: Timestamp information")


        # Test 13: Supported delivery city

        assert result["delivery_support"][
            "supported"
        ] is True

        passed += 1

        print("PASS 13: Supported delivery city")


        # Test 14: Unsupported delivery city

        unsupported_result = get_address_by_id(
            user1,
            unsupported_address["id"]
        )

        assert unsupported_result["city"] == "Hapur"

        assert unsupported_result["delivery_support"][
            "supported"
        ] is False

        passed += 1

        print("PASS 14: Unsupported delivery city")


        # Test 15: Retrieve another owned address

        office_result = get_address_by_id(
            user1,
            office_address["id"]
        )

        assert office_result["label"] == "Office"

        assert office_result["id"] != result["id"]

        assert office_result["is_default"] is False

        passed += 1

        print("PASS 15: Non-default owned address retrieved")


        # Test 16: Second customer retrieves own address

        second_result = get_address_by_id(
            user2,
            other_customer_address["id"]
        )

        assert second_result["user_id"] == user2

        assert second_result["id"] == (
            other_customer_address["id"]
        )

        assert second_result["is_default"] is True

        passed += 1

        print("PASS 16: Second customer own default address")


        # Test 17: First customer cannot access second

        assert expect_error(
            AddressNotFoundError,
            get_address_by_id,
            user1,
            other_customer_address["id"]
        )

        passed += 1

        print("PASS 17: Cross-customer access rejected")


        # Test 18: Second customer cannot access first

        assert expect_error(
            AddressNotFoundError,
            get_address_by_id,
            user2,
            home_address["id"]
        )

        passed += 1

        print("PASS 18: Reverse cross-customer access rejected")


        # Test 19: Missing address

        missing_address_id = str(uuid4())

        assert expect_error(
            AddressNotFoundError,
            get_address_by_id,
            user1,
            missing_address_id
        )

        passed += 1

        print("PASS 19: Missing address rejected")


        # Test 20: Identical missing and unauthorized errors

        error_messages = []


        for address_id in [
            missing_address_id,
            other_customer_address["id"]
        ]:

            try:

                get_address_by_id(
                    user1,
                    address_id
                )

            except AddressNotFoundError as error:

                error_messages.append(
                    str(error)
                )


        assert error_messages == [
            "Address not found.",
            "Address not found."
        ]

        passed += 1

        print("PASS 20: Identical privacy-safe errors")


        # Test 21: Customer without saved addresses

        assert expect_error(
            AddressNotFoundError,
            get_address_by_id,
            empty_user,
            home_address["id"]
        )

        passed += 1

        print("PASS 21: Empty customer access rejected")


        # Test 22: Unknown customer

        assert expect_error(
            CustomerNotFoundError,
            get_address_by_id,
            unknown_user,
            home_address["id"]
        )

        passed += 1

        print("PASS 22: Unknown customer rejected")


        # Test 23: Inactive customer

        assert expect_error(
            InactiveCustomerError,
            get_address_by_id,
            inactive_user,
            home_address["id"]
        )

        passed += 1

        print("PASS 23: Inactive customer rejected")


        # Test 24: Invalid customer identifiers

        for value in [
            None,
            True,
            123,
            "",
            "invalid-customer",
            [],
            {}
        ]:

            assert expect_error(
                ValueError,
                get_address_by_id,
                value,
                home_address["id"]
            )


        passed += 1

        print("PASS 24: Invalid customer IDs rejected")


        # Test 25: Invalid address identifiers

        for value in [
            None,
            False,
            123,
            "",
            "invalid-address",
            [],
            {}
        ]:

            assert expect_error(
                ValueError,
                get_address_by_id,
                user1,
                value
            )


        passed += 1

        print("PASS 25: Invalid address IDs rejected")


        # Test 26: Uppercase UUID normalization

        uppercase_result = get_address_by_id(
            user1.upper(),
            home_address["id"].upper()
        )

        assert uppercase_result == home_address

        passed += 1

        print("PASS 26: Uppercase UUID normalization")


        # Test 27: UUID whitespace normalization

        whitespace_result = get_address_by_id(
            f"  {user1}  ",
            f"  {home_address['id']}  "
        )

        assert whitespace_result == home_address

        passed += 1

        print("PASS 27: UUID whitespace normalization")


        # Test 28: SQL injection input rejection

        assert expect_error(
            ValueError,
            get_address_by_id,
            user1,
            "' OR 1=1 --"
        )

        assert expect_error(
            ValueError,
            get_address_by_id,
            "' OR 1=1 --",
            home_address["id"]
        )

        passed += 1

        print("PASS 28: SQL injection inputs rejected")


        # Test 29: Sensitive fields excluded

        assert "password" not in result

        assert "password_hash" not in result

        assert "access_token" not in result

        passed += 1

        print("PASS 29: Sensitive fields excluded")


        # Test 30: Consistency with address listing

        address_list = get_addresses(user1)

        matching_address = next(
            address
            for address in address_list["addresses"]
            if address["id"] == home_address["id"]
        )

        assert matching_address == result

        passed += 1

        print("PASS 30: Address listing consistency")


        # Test 31: Repeated retrieval consistency

        first_result = get_address_by_id(
            user1,
            home_address["id"]
        )

        second_result = get_address_by_id(
            user1,
            home_address["id"]
        )

        assert first_result == second_result

        passed += 1

        print("PASS 31: Repeated retrieval consistency")


        # Test 32: Response modification isolation

        modified_result = get_address_by_id(
            user1,
            home_address["id"]
        )

        modified_result["label"] = "Changed Label"

        original_result = get_address_by_id(
            user1,
            home_address["id"]
        )

        assert original_result["label"] == "Home"

        passed += 1

        print("PASS 32: Response modification isolated")


        # Test 33: Changed default address retrieval

        changed_default = set_default_address(
            user1,
            office_address["id"]
        )

        assert changed_default["id"] == office_address["id"]

        assert changed_default["is_default"] is True


        default_result = get_address_by_id(
            user1,
            office_address["id"]
        )

        assert default_result["id"] == office_address["id"]

        assert default_result["is_default"] is True


        previous_default = get_address_by_id(
            user1,
            home_address["id"]
        )

        assert previous_default["is_default"] is False


        other_default = get_address_by_id(
            user2,
            other_customer_address["id"]
        )

        assert other_default["is_default"] is True

        passed += 1

        print("PASS 33: Changed default address retrieved")


        # Test 34: Retrieval preserves database records

        before = get_addresses(user1)

        for address in before["addresses"]:

            get_address_by_id(
                user1,
                address["id"]
            )


        after = get_addresses(user1)

        assert before == after

        assert count_customer_addresses(user1) == 3

        assert count_customer_addresses(user2) == 1

        passed += 1

        print("PASS 34: Database records preserved")


        # Verify completed test groups

        assert passed == 34


    finally:

        # Remove only temporary test customers

        cleanup_test_customers(
            [
                user1,
                user2,
                inactive_user,
                empty_user
            ]
        )

        print("\nTemporary test customers removed.")


    # Test 35: Cascading address cleanup

    for user_id in [
        user1,
        user2,
        inactive_user,
        empty_user
    ]:

        assert count_customer_addresses(
            user_id
        ) == 0


    passed += 1

    print("PASS 35: Cascading address cleanup")


    # Verify final test count

    assert passed == 35


    # Display final test result

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} GET ADDRESS BY ID TESTS PASSED"
    )

    print("=" * 60)


# Run tests directly

if __name__ == "__main__":

    run_tests()