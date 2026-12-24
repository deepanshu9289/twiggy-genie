from uuid import uuid4

from app.database import get_connection

from app.address_service import (
    add_address,
    get_addresses,
    set_default_address,
    CustomerNotFoundError,
    InactiveCustomerError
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


# Run saved address retrieval tests

def run_tests():

    passed = 0


    # Generate temporary customer identifiers

    user1 = str(uuid4())

    user2 = str(uuid4())

    empty_user = str(uuid4())

    inactive_user = str(uuid4())

    unknown_user = str(uuid4())


    try:

        # Create temporary customer accounts

        create_test_customer(user1)

        create_test_customer(user2)

        create_test_customer(empty_user)

        create_test_customer(inactive_user, 0)


        # Test 1: Customer with no saved addresses

        result = get_addresses(empty_user)

        assert result["user_id"] == empty_user

        assert result["total_addresses"] == 0

        assert result["addresses"] == []

        passed += 1

        print("PASS 1: Empty address list")


        # Create first customer address

        home_input = create_sample_address()

        home_input["label"] = "Home"

        home_address = add_address(
            user1,
            home_input
        )


        # Test 2: Retrieve single address

        result = get_addresses(user1)

        assert result["total_addresses"] == 1

        assert len(result["addresses"]) == 1

        assert result["addresses"][0]["id"] == (
            home_address["id"]
        )

        passed += 1

        print("PASS 2: Single address retrieved")


        # Create office address

        office_input = create_sample_address()

        office_input["label"] = "Office"

        office_address = add_address(
            user1,
            office_input
        )


        # Create college address

        college_input = create_sample_address()

        college_input["label"] = "College"

        college_input["city"] = "Bangalore"

        college_input["state"] = "KA"

        college_input["postal_code"] = "560001"

        college_input["latitude"] = 12.9716

        college_input["longitude"] = 77.5946

        college_address = add_address(
            user1,
            college_input
        )


        # Create unsupported city address

        other_input = create_sample_address()

        other_input["label"] = "Other"

        other_input["city"] = "Hapur"

        other_input["state"] = "UP"

        other_input["postal_code"] = "245101"

        other_input["latitude"] = 28.7306

        other_input["longitude"] = 77.7759

        other_address = add_address(
            user1,
            other_input
        )


        # Create address for second customer

        second_customer_address = add_address(

            user2,

            create_sample_address()

        )


        # Test 3: Retrieve multiple addresses

        result = get_addresses(user1)

        assert result["total_addresses"] == 4

        assert len(result["addresses"]) == 4

        passed += 1

        print("PASS 3: Multiple addresses retrieved")


        # Test 4: Correct response structure

        assert set(result.keys()) == {

            "user_id",
            "total_addresses",
            "addresses"

        }

        passed += 1

        print("PASS 4: Correct response structure")


        # Test 5: Correct customer identifier

        assert result["user_id"] == user1

        passed += 1

        print("PASS 5: Correct customer identifier")


        # Test 6: Address count matches database

        assert result["total_addresses"] == (
            count_customer_addresses(user1)
        )

        passed += 1

        print("PASS 6: Correct database address count")


        # Test 7: All expected addresses retrieved

        retrieved_ids = {

            address["id"]

            for address in result["addresses"]

        }

        expected_ids = {

            home_address["id"],
            office_address["id"],
            college_address["id"],
            other_address["id"]

        }

        assert retrieved_ids == expected_ids

        passed += 1

        print("PASS 7: All expected addresses retrieved")


        # Test 8: Address ownership protection

        assert all(

            address["user_id"] == user1

            for address in result["addresses"]

        )

        assert second_customer_address["id"] not in (
            retrieved_ids
        )

        passed += 1

        print("PASS 8: Address ownership protected")


        # Test 9: Second customer isolation

        second_result = get_addresses(user2)

        assert second_result["total_addresses"] == 1

        assert second_result["addresses"][0]["id"] == (
            second_customer_address["id"]
        )

        passed += 1

        print("PASS 9: Second customer isolated")


        # Test 10: Address serialization

        assert all(

            isinstance(address, dict)

            for address in result["addresses"]

        )

        passed += 1

        print("PASS 10: Address serialization")


        # Test 11: Correct coordinate data types

        for address in result["addresses"]:

            assert type(address["latitude"]) is float

            assert type(address["longitude"]) is float

        passed += 1

        print("PASS 11: Coordinate data types")


        # Test 12: Correct default flag data type

        for address in result["addresses"]:

            assert type(address["is_default"]) is bool

        passed += 1

        print("PASS 12: Default flag data type")


        # Test 13: Postal code and phone data types

        for address in result["addresses"]:

            assert isinstance(
                address["postal_code"],
                str
            )

            assert isinstance(
                address["phone"],
                str
            )

        passed += 1

        print("PASS 13: Postal code and phone types")


        # Test 14: Delivery support metadata

        for address in result["addresses"]:

            assert "delivery_support" in address

            assert "supported" in (
                address["delivery_support"]
            )

        passed += 1

        print("PASS 14: Delivery support metadata")


        # Test 15: Supported and unsupported cities

        supported_addresses = [

            address

            for address in result["addresses"]

            if address["delivery_support"]["supported"]

        ]

        unsupported_addresses = [

            address

            for address in result["addresses"]

            if not address["delivery_support"]["supported"]

        ]

        assert len(supported_addresses) == 3

        assert len(unsupported_addresses) == 1

        assert unsupported_addresses[0]["city"] == "Hapur"

        passed += 1

        print("PASS 15: Delivery city classification")


        # Test 16: Sensitive fields excluded

        for address in result["addresses"]:

            assert "password" not in address

            assert "password_hash" not in address

            assert "access_token" not in address

        passed += 1

        print("PASS 16: Sensitive fields excluded")


        # Prepare deterministic timestamps for sorting tests

        conn = get_connection()


        try:

            for address_id, timestamp in [

                (
                    home_address["id"],
                    "2026-01-01 10:00:00"
                ),

                (
                    office_address["id"],
                    "2026-01-04 10:00:00"
                ),

                (
                    college_address["id"],
                    "2026-01-03 10:00:00"
                ),

                (
                    other_address["id"],
                    "2026-01-02 10:00:00"
                )

            ]:

                conn.execute(

                    """
                    UPDATE customer_addresses
                    SET created_at = ?
                    WHERE id = ?
                    AND user_id = ?
                    """,

                    (
                        timestamp,
                        address_id,
                        user1
                    )

                )


            conn.commit()


        finally:

            conn.close()


        # Test 17: Automatic default and newest-first sorting

        result = get_addresses(user1)

        labels = [

            address["label"]

            for address in result["addresses"]

        ]

        assert labels == [

            "Home",
            "Office",
            "College",
            "Other"

        ]

        assert result["addresses"][0]["is_default"] is True

        assert sum(

            address["is_default"]

            for address in result["addresses"]

        ) == 1

        passed += 1

        print("PASS 17: Automatic default and newest-first sorting")


        

        # Change the default address to College for testing

        changed_default = set_default_address(

            user1,

            college_address["id"]

        )

        assert changed_default["id"] == college_address["id"]

        assert changed_default["is_default"] is True

        

        # Test 18: Changed default address appears first

        result = get_addresses(user1)

        assert result["addresses"][0]["id"] == (

            college_address["id"]

        )

        assert result["addresses"][0]["is_default"] is True

        assert all(

            address["is_default"] is False

            for address in result["addresses"][1:]

        )

        passed += 1

        print("PASS 18: Changed default address appears first")


        

        # Test 19: Remaining addresses sorted correctly

        labels = [

            address["label"]

            for address in result["addresses"]

        ]

        assert labels == [

            "College",
            "Office",
            "Other",
            "Home"

        ]

        passed += 1

        print("PASS 19: Remaining addresses sorted correctly")


        # Prepare identical timestamps for tie-breaking

        conn = get_connection()


        try:

            conn.execute(

                """
                UPDATE customer_addresses
                SET created_at = ?
                WHERE user_id = ?
                AND is_default = 0
                """,

                (
                    "2026-01-05 10:00:00",
                    user1
                )

            )

            conn.commit()


        finally:

            conn.close()


        # Test 20: Deterministic sorting for equal timestamps

        result = get_addresses(user1)

        non_default_ids = [

            address["id"]

            for address in result["addresses"]

            if not address["is_default"]

        ]

        assert non_default_ids == sorted(
            non_default_ids
        )

        passed += 1

        print("PASS 20: Deterministic timestamp tie-breaking")


        # Test 21: Unknown customer rejected

        assert expect_error(

            CustomerNotFoundError,

            get_addresses,

            unknown_user

        )

        passed += 1

        print("PASS 21: Unknown customer rejected")


        # Test 22: Inactive customer rejected

        assert expect_error(

            InactiveCustomerError,

            get_addresses,

            inactive_user

        )

        passed += 1

        print("PASS 22: Inactive customer rejected")


        # Test 23: Invalid customer identifiers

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

                get_addresses,

                value

            )

        passed += 1

        print("PASS 23: Invalid identifiers rejected")


        # Test 24: Uppercase customer UUID normalization

        result = get_addresses(
            user1.upper()
        )

        assert result["user_id"] == user1

        assert result["total_addresses"] == 4

        passed += 1

        print("PASS 24: Uppercase UUID normalized")


        # Test 25: SQL injection attempt rejected

        assert expect_error(

            ValueError,

            get_addresses,

            "' OR 1=1 --"

        )

        passed += 1

        print("PASS 25: SQL injection input rejected")


        # Test 26: Repeated retrieval consistency

        first_result = get_addresses(user1)

        second_result = get_addresses(user1)

        assert first_result == second_result

        passed += 1

        print("PASS 26: Repeated retrieval consistent")


        # Test 27: Retrieval does not modify database

        count_before = count_customer_addresses(
            user1
        )

        get_addresses(user1)

        get_addresses(user1)

        count_after = count_customer_addresses(
            user1
        )

        assert count_before == count_after == 4

        passed += 1

        print("PASS 27: Retrieval preserves address count")


        # Test 28: Empty customer remains isolated

        result = get_addresses(empty_user)

        assert result["total_addresses"] == 0

        assert result["addresses"] == []

        passed += 1

        print("PASS 28: Empty customer remains isolated")


        # Verify completed test groups

        assert passed == 28


    finally:

        # Remove only temporary test customers

        cleanup_test_customers(

            [
                user1,
                user2,
                empty_user,
                inactive_user
            ]

        )

        print("\nTemporary test customers removed.")


    # Test 29: Cascading address cleanup

    for user_id in [

        user1,
        user2,
        empty_user,
        inactive_user

    ]:

        assert count_customer_addresses(
            user_id
        ) == 0

    passed += 1

    print("PASS 29: Cascading address cleanup")


    # Verify final test count

    assert passed == 29


    # Display final test result

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} GET ADDRESSES TESTS PASSED"
    )

    print("=" * 60)


# Run tests directly

if __name__ == "__main__":

    run_tests()