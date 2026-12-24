import sqlite3

from uuid import uuid4

from unittest.mock import patch

from app.database import get_connection

from app.address_service import (
    add_address,
    get_addresses,
    get_address_by_id,
    get_default_address,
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
    count_customer_addresses,
    cleanup_test_customers
)


# Run automated address deletion tests

def run_tests():

    passed = 0

    # Generate temporary customer identifiers

    user1 = str(uuid4())
    user2 = str(uuid4())
    inactive_user = str(uuid4())
    unknown_user = str(uuid4())
    empty_user = str(uuid4())

    try:

        # Create temporary customer accounts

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


        # Create College address

        college_input = create_sample_address()

        college_input["label"] = "College"

        college_address = add_address(
            user1,
            college_input
        )


        # Create another customer's address

        other_address = add_address(
            user2,
            create_sample_address()
        )


        # Test 1: Initial address counts

        assert count_customer_addresses(user1) == 3

        assert count_customer_addresses(user2) == 1

        assert home_address["is_default"] is True

        assert office_address["is_default"] is False

        assert college_address["is_default"] is False

        assert other_address["is_default"] is True

        passed += 1

        print("PASS 1: Initial address counts and defaults")


        # Test 2: Delete valid owned address

        result = delete_address(
            user1,
            office_address["id"]
        )

        assert result["deleted"] is True

        passed += 1

        print("PASS 2: Owned address deleted")


        # Test 3: Correct success message

        assert result["message"] == (
            "Delivery address deleted successfully."
        )

        passed += 1

        print("PASS 3: Correct success message")


        # Test 4: Correct deleted address identifier

        assert result["address_id"] == (
            office_address["id"]
        )

        passed += 1

        print("PASS 4: Correct address identifier")


        # Test 5: Correct customer identifier

        assert result["user_id"] == user1

        passed += 1

        print("PASS 5: Correct customer identifier")


        # Test 6: Non-default deletion flag

        assert result["was_default"] is False

        assert get_default_address(user1)["id"] == (
            home_address["id"]
        )

        passed += 1

        print("PASS 6: Non-default deletion preserves default")


        # Test 7: Correct remaining address count

        assert result["remaining_addresses"] == 2

        assert count_customer_addresses(user1) == 2

        passed += 1

        print("PASS 7: Remaining address count")


        # Test 8: Correct response structure

        assert set(result.keys()) == {

            "message",
            "deleted",
            "address_id",
            "user_id",
            "was_default",
            "remaining_addresses"

        }

        passed += 1

        print("PASS 8: Correct response structure")


        # Test 9: Deleted address no longer retrievable

        assert expect_error(
            AddressNotFoundError,
            get_address_by_id,
            user1,
            office_address["id"]
        )

        passed += 1

        print("PASS 9: Deleted address unavailable")


        # Test 10: Deleted address absent from listing

        addresses = get_addresses(user1)

        retrieved_ids = {

            address["id"]

            for address in addresses["addresses"]

        }

        assert office_address["id"] not in retrieved_ids

        passed += 1

        print("PASS 10: Deleted address absent from listing")


        # Test 11: Remaining addresses preserved

        assert retrieved_ids == {

            home_address["id"],
            college_address["id"]

        }

        passed += 1

        print("PASS 11: Remaining addresses preserved")


        # Test 12: Remaining address data unchanged

        assert get_address_by_id(
            user1,
            home_address["id"]
        ) == home_address

        assert get_address_by_id(
            user1,
            college_address["id"]
        ) == college_address

        passed += 1

        print("PASS 12: Remaining address data unchanged")


        # Test 13: Other customer address preserved

        assert get_address_by_id(
            user2,
            other_address["id"]
        ) == other_address

        passed += 1

        print("PASS 13: Other customer address preserved")


        # Test 14: Repeated deletion rejected

        assert expect_error(
            AddressNotFoundError,
            delete_address,
            user1,
            office_address["id"]
        )

        passed += 1

        print("PASS 14: Repeated deletion rejected")


        # Test 15: Missing address rejected

        missing_address_id = str(uuid4())

        assert expect_error(
            AddressNotFoundError,
            delete_address,
            user1,
            missing_address_id
        )

        passed += 1

        print("PASS 15: Missing address rejected")


        # Test 16: Cross-customer deletion rejected

        assert expect_error(
            AddressNotFoundError,
            delete_address,
            user1,
            other_address["id"]
        )

        passed += 1

        print("PASS 16: Cross-customer deletion rejected")


        # Test 17: Reverse cross-customer deletion rejected

        assert expect_error(
            AddressNotFoundError,
            delete_address,
            user2,
            home_address["id"]
        )

        passed += 1

        print("PASS 17: Reverse cross-customer deletion rejected")


        # Test 18: Identical privacy-safe errors

        error_messages = []

        for address_id in [

            missing_address_id,
            other_address["id"]

        ]:

            try:

                delete_address(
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

        print("PASS 18: Identical privacy-safe errors")


        # Test 19: Unknown customer rejected

        assert expect_error(
            CustomerNotFoundError,
            delete_address,
            unknown_user,
            home_address["id"]
        )

        passed += 1

        print("PASS 19: Unknown customer rejected")


        # Test 20: Inactive customer rejected

        assert expect_error(
            InactiveCustomerError,
            delete_address,
            inactive_user,
            home_address["id"]
        )

        passed += 1

        print("PASS 20: Inactive customer rejected")


        # Test 21: Customer without addresses rejected

        assert expect_error(
            AddressNotFoundError,
            delete_address,
            empty_user,
            home_address["id"]
        )

        passed += 1

        print("PASS 21: Empty customer access rejected")


        # Test 22: Invalid customer identifiers

        for invalid_id in [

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
                delete_address,
                invalid_id,
                home_address["id"]
            )

        passed += 1

        print("PASS 22: Invalid customer IDs rejected")


        # Test 23: Invalid address identifiers

        for invalid_id in [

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
                delete_address,
                user1,
                invalid_id
            )

        passed += 1

        print("PASS 23: Invalid address IDs rejected")


        # Test 24: SQL injection inputs rejected

        assert expect_error(
            ValueError,
            delete_address,
            user1,
            "' OR 1=1 --"
        )

        assert expect_error(
            ValueError,
            delete_address,
            "' OR 1=1 --",
            home_address["id"]
        )

        passed += 1

        print("PASS 24: SQL injection inputs rejected")


        # Test 25: Failed deletions preserve all records

        assert count_customer_addresses(user1) == 2

        assert count_customer_addresses(user2) == 1

        assert get_address_by_id(
            user2,
            other_address["id"]
        ) == other_address

        assert get_default_address(user1) == home_address

        passed += 1

        print("PASS 25: Failed deletions preserve records")


        # Create temporary address for UUID tests

        temporary_address = add_address(
            user1,
            create_sample_address()
        )


        # Test 26: Uppercase UUID normalization

        result = delete_address(
            user1.upper(),
            temporary_address["id"].upper()
        )

        assert result["deleted"] is True

        assert result["user_id"] == user1

        assert result["address_id"] == (
            temporary_address["id"]
        )

        passed += 1

        print("PASS 26: Uppercase UUID normalization")


        # Create temporary address for whitespace test

        temporary_address = add_address(
            user1,
            create_sample_address()
        )


        # Test 27: UUID whitespace normalization

        result = delete_address(
            f"  {user1}  ",
            f"  {temporary_address['id']}  "
        )

        assert result["deleted"] is True

        assert result["remaining_addresses"] == 2

        passed += 1

        print("PASS 27: UUID whitespace normalization")


        # Verify automatic Home default before deletion

        current_default = get_default_address(user1)

        assert current_default is not None

        assert current_default["id"] == home_address["id"]

        assert current_default["is_default"] is True


        # Test 28: Delete default address

        result = delete_address(
            user1,
            home_address["id"]
        )

        assert result["deleted"] is True

        assert result["was_default"] is True

        passed += 1

        print("PASS 28: Default address deleted")


        # Test 29: Remaining address count after default deletion

        assert result["remaining_addresses"] == 1

        assert count_customer_addresses(user1) == 1

        passed += 1

        print("PASS 29: Count after default deletion")


        # Test 30: Automatic default replacement

        remaining = get_addresses(user1)

        assert remaining["total_addresses"] == 1

        assert remaining["addresses"][0]["id"] == (
            college_address["id"]
        )

        assert remaining["addresses"][0][
            "is_default"
        ] is True

        assert sum(

            address["is_default"]

            for address in remaining["addresses"]

        ) == 1

        replacement_default = get_default_address(user1)

        assert replacement_default is not None

        assert replacement_default["id"] == (
            college_address["id"]
        )

        assert replacement_default["is_default"] is True

        assert replacement_default == remaining["addresses"][0]

        assert get_default_address(user2) == other_address

        passed += 1

        print("PASS 30: Automatic default replacement verified")


        # Test 31: Deleted address cannot be updated

        assert expect_error(
            AddressNotFoundError,
            update_address,
            user1,
            home_address["id"],
            {"label": "Office"}
        )

        passed += 1

        print("PASS 31: Deleted address cannot be updated")


        # Test 32: Sensitive information excluded

        for field in [

            "password",
            "password_hash",
            "access_token",
            "phone",
            "recipient_name",
            "address_line1",
            "latitude",
            "longitude"

        ]:

            assert field not in result

        passed += 1

        print("PASS 32: Sensitive information excluded")


        # Capture updated College address before rollback tests

        college_before_rollback = get_address_by_id(
            user1,
            college_address["id"]
        )

        assert college_before_rollback["is_default"] is True


        # Test 33: Rollback after SQLite deletion failure

        conn = get_connection()

        try:

            # Temporary trigger affects only this test address

            conn.execute(

                f"""
                CREATE TRIGGER test_delete_{college_address['id'].replace('-', '')}
                AFTER DELETE ON customer_addresses
                WHEN OLD.id = '{college_address['id']}'
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Simulated deletion failure'
                    );
                END
                """

            )

            conn.commit()

        finally:

            conn.close()


        try:

            assert expect_error(
                AddressDatabaseError,
                delete_address,
                user1,
                college_address["id"]
            )

            assert get_address_by_id(
                user1,
                college_address["id"]
            ) == college_before_rollback

            assert get_default_address(user1) == (
                college_before_rollback
            )

            assert count_customer_addresses(user1) == 1

        finally:

            # Remove temporary testing trigger

            conn = get_connection()

            try:

                trigger_name = (

                    "test_delete_"

                    + college_address["id"].replace("-", "")

                )

                conn.execute(
                    f"DROP TRIGGER IF EXISTS {trigger_name}"
                )

                conn.commit()

            finally:

                conn.close()

        passed += 1

        print("PASS 33: SQLite deletion rollback verified")


        # Test 34: Rollback after successful DELETE statement

        class FailingConnection:

            def __init__(self, connection):

                self.connection = connection


            def execute(self, sql, parameters=()):

                if "SELECT COUNT(*)" in sql:

                    raise RuntimeError(
                        "Simulated post-delete failure"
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
                college_address["id"]
            )


        assert get_address_by_id(
            user1,
            college_address["id"]
        ) == college_before_rollback

        assert get_default_address(user1) == (
            college_before_rollback
        )

        assert count_customer_addresses(user1) == 1

        assert get_default_address(user2) == other_address

        passed += 1

        print("PASS 34: Post-delete rollback verified")


        # Test 35: Database usable after rollback

        result = delete_address(
            user1,
            college_address["id"]
        )

        assert result["deleted"] is True

        assert result["was_default"] is True

        passed += 1

        print("PASS 35: Database usable after rollback")


        # Test 36: Last address deletion

        assert result["remaining_addresses"] == 0

        assert count_customer_addresses(user1) == 0

        assert get_default_address(user1) is None

        passed += 1

        print("PASS 36: Last address deleted and default cleared")


        # Test 37: Empty listing after deleting all addresses

        addresses = get_addresses(user1)

        assert addresses["total_addresses"] == 0

        assert addresses["addresses"] == []

        passed += 1

        print("PASS 37: Empty address listing")


        # Test 38: Other customer remains unaffected

        assert count_customer_addresses(user2) == 1

        assert get_address_by_id(
            user2,
            other_address["id"]
        ) == other_address

        assert get_default_address(user2) == other_address

        passed += 1

        print("PASS 38: Other customer remains unaffected")


        # Test 39: Customer account remains active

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

            assert row is not None

            assert row["is_active"] == 1

        finally:

            conn.close()

        passed += 1

        print("PASS 39: Customer account preserved")


        # Test 40: Create new address after deleting all

        new_address = add_address(
            user1,
            create_sample_address()
        )

        assert new_address["user_id"] == user1

        assert count_customer_addresses(user1) == 1

        assert new_address["is_default"] is True

        assert get_default_address(user1) == new_address

        passed += 1

        print("PASS 40: New address automatically becomes default")


        # Test 41: Deleted address IDs are not reused

        assert new_address["id"] not in {

            home_address["id"],
            office_address["id"],
            college_address["id"]

        }

        passed += 1

        print("PASS 41: New unique address ID")


        # Verify completed test groups

        assert passed == 41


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


    # Test 42: Cascading address cleanup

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

    print("PASS 42: Cascading address cleanup")


    # Verify final test count

    assert passed == 42


    # Display final test result

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} DELETE ADDRESS TESTS PASSED"
    )

    print("=" * 60)


# Run tests directly

if __name__ == "__main__":

    run_tests()