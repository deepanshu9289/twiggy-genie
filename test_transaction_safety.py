import sqlite3
import hashlib

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, MagicMock
from uuid import uuid4

import app.database as database

from app.database import (
    get_connection,
    create_users_table,
    create_customer_profile_tables
)

from app.transaction_manager import (
    database_transaction
)

from app.address_service import (
    add_address,
    get_addresses,
    get_default_address,
    set_default_address,
    AddressDatabaseError
)

from test_add_address import (
    create_test_customer,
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


# Run transaction safety tests

def run_transaction_tests():

    passed = 0


    def report(message):

        nonlocal passed

        passed += 1

        print(f"PASS {passed}: {message}")


    # Create temporary customers

    user1 = str(uuid4())
    user2 = str(uuid4())

    create_test_customer(user1)
    create_test_customer(user2)


    # Create temporary addresses

    home = add_address(
        user1,
        create_address_input("Home")
    )

    office = add_address(
        user1,
        create_address_input("Office")
    )

    other = add_address(
        user2,
        create_address_input("Home")
    )


    # Test 1: Read transaction

    with database_transaction() as conn:

        result = conn.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        assert result == 2

    report("Read transaction successful")


    # Test 2: Write transaction commit

    with database_transaction(write=True) as conn:

        conn.execute(
            """
            UPDATE users
            SET full_name = ?
            WHERE id = ?
            """,
            ("Transaction Test Customer", user1)
        )

    conn = get_connection()

    try:

        result = conn.execute(
            """
            SELECT full_name
            FROM users
            WHERE id = ?
            """,
            (user1,)
        ).fetchone()[0]

        assert result == "Transaction Test Customer"

    finally:

        conn.close()

    report("Write transaction committed")


    # Test 3: Runtime exception rollback

    before = get_addresses(user1)

    try:

        with database_transaction(write=True) as conn:

            conn.execute(
                """
                UPDATE customer_addresses
                SET label = ?
                WHERE id = ?
                """,
                ("Gym", home["id"])
            )

            raise RuntimeError(
                "Simulated transaction failure"
            )

    except RuntimeError:

        pass

    else:

        raise AssertionError(
            "Expected RuntimeError was not raised."
        )

    assert get_addresses(user1) == before

    report("Runtime exception rolled back")


    # Test 4: SQLite exception rollback

    before = get_addresses(user1)

    try:

        with database_transaction(write=True) as conn:

            conn.execute(
                """
                UPDATE customer_addresses
                SET label = ?
                WHERE id = ?
                """,
                ("Gym", home["id"])
            )

            conn.execute(
                "SELECT * FROM nonexistent_table"
            )

    except sqlite3.Error:

        pass

    else:

        raise AssertionError(
            "Expected SQLite error was not raised."
        )

    assert get_addresses(user1) == before

    report("SQLite exception rolled back")


    # Test 5: Unique default constraint rollback

    before = get_addresses(user1)

    try:

        with database_transaction(write=True) as conn:

            conn.execute(
                """
                UPDATE customer_addresses
                SET is_default = 1
                WHERE id = ?
                """,
                (office["id"],)
            )

    except sqlite3.IntegrityError:

        pass

    else:

        raise AssertionError(
            "Expected integrity error was not raised."
        )

    assert get_addresses(user1) == before

    report("Unique default constraint protected")


    # Test 6: Read transaction mode

    mock_conn = MagicMock()

    with patch(
        "app.transaction_manager.get_connection",
        return_value=mock_conn
    ):

        with database_transaction():

            pass

    mock_conn.execute.assert_called_once_with(
        "BEGIN"
    )

    report("Read transaction mode verified")


    # Test 7: Write transaction mode

    mock_conn = MagicMock()

    with patch(
        "app.transaction_manager.get_connection",
        return_value=mock_conn
    ):

        with database_transaction(write=True):

            pass

    mock_conn.execute.assert_called_once_with(
        "BEGIN IMMEDIATE"
    )

    report("Write transaction mode verified")


    # Test 8: Successful commit called once

    mock_conn.commit.assert_called_once()

    report("Successful commit called once")


    # Test 9: Successful connection cleanup

    mock_conn.close.assert_called_once()

    report("Successful connection cleanup")


    # Test 10: No rollback on success

    mock_conn.rollback.assert_not_called()

    report("No unnecessary rollback")


    # Test 11: Exception triggers rollback

    mock_conn = MagicMock()

    with patch(
        "app.transaction_manager.get_connection",
        return_value=mock_conn
    ):

        try:

            with database_transaction(write=True):

                raise RuntimeError("Test failure")

        except RuntimeError:

            pass

        else:

            raise AssertionError(
                "Expected RuntimeError."
            )

    mock_conn.rollback.assert_called_once()

    report("Exception triggers rollback")


    # Test 12: No commit after failure

    mock_conn.commit.assert_not_called()

    report("Failed transaction not committed")


    # Test 13: Cleanup after failure

    mock_conn.close.assert_called_once()

    report("Connection cleaned after failure")


    # Test 14: Connection-opening failure

    with patch(
        "app.transaction_manager.get_connection",
        side_effect=sqlite3.OperationalError(
            "Connection unavailable"
        )
    ):

        try:

            with database_transaction():

                pass

        except sqlite3.OperationalError:

            pass

        else:

            raise AssertionError(
                "Expected connection error."
            )

    report("Connection-opening failure handled")


    # Test 15: Transaction begin failure

    mock_conn = MagicMock()

    mock_conn.execute.side_effect = (
        sqlite3.OperationalError(
            "Unable to begin transaction"
        )
    )

    with patch(
        "app.transaction_manager.get_connection",
        return_value=mock_conn
    ):

        try:

            with database_transaction():

                pass

        except sqlite3.OperationalError:

            pass

        else:

            raise AssertionError(
                "Expected begin failure."
            )

    mock_conn.rollback.assert_called_once()

    mock_conn.close.assert_called_once()

    mock_conn.commit.assert_not_called()

    report("Transaction begin failure handled")


    # Test 16: Commit failure

    mock_conn = MagicMock()

    mock_conn.commit.side_effect = (
        sqlite3.OperationalError(
            "Simulated commit failure"
        )
    )

    with patch(
        "app.transaction_manager.get_connection",
        return_value=mock_conn
    ):

        try:

            with database_transaction(write=True):

                pass

        except sqlite3.OperationalError:

            pass

        else:

            raise AssertionError(
                "Expected commit failure."
            )

    mock_conn.rollback.assert_called_once()

    mock_conn.close.assert_called_once()

    report("Commit failure triggers rollback")


    # Test 17: Rollback failure preserves original error

    mock_conn = MagicMock()

    mock_conn.rollback.side_effect = (
        sqlite3.OperationalError(
            "Rollback failed"
        )
    )

    with patch(
        "app.transaction_manager.get_connection",
        return_value=mock_conn
    ):

        with patch(
            "app.transaction_manager.logger.error"
        ) as mock_logger:

            try:

                with database_transaction(write=True):

                    raise RuntimeError(
                        "Original operation failure"
                    )

            except RuntimeError as error:

                assert str(error) == (
                    "Original operation failure"
                )

            else:

                raise AssertionError(
                    "Expected original error."
                )

            mock_logger.assert_called_once()

    mock_conn.close.assert_called_once()

    report("Original error preserved after rollback failure")


    # Test 18: Connection cleanup failure logged

    mock_conn = MagicMock()

    mock_conn.close.side_effect = (
        sqlite3.OperationalError(
            "Cleanup failed"
        )
    )

    with patch(
        "app.transaction_manager.get_connection",
        return_value=mock_conn
    ):

        with patch(
            "app.transaction_manager.logger.error"
        ) as mock_logger:

            with database_transaction():

                pass

            mock_logger.assert_called_once()

    mock_conn.commit.assert_called_once()

    report("Connection cleanup failure logged")


    # Test 19: Invalid transaction modes rejected

    for invalid_mode in [
        None,
        0,
        1,
        "true",
        [],
        {}
    ]:

        try:

            with database_transaction(
                write=invalid_mode
            ):

                pass

        except ValueError:

            pass

        else:

            raise AssertionError(
                "Invalid transaction mode accepted."
            )

    report("Invalid transaction modes rejected")


    # Test 20: Default retrieval integration

    assert get_default_address(user1) == home

    report("Default retrieval integration successful")


    # Test 21: Default switching integration

    result = set_default_address(
        user1,
        office["id"]
    )

    assert result["is_default"] is True

    assert result["id"] == office["id"]

    report("Default switching integration successful")


    # Test 22: Exactly one default maintained

    assert count_default_addresses(user1) == 1

    report("Default uniqueness maintained")


    # Test 23: Customer isolation

    assert get_default_address(user2) == other

    report("Customer isolation maintained")


    # Test 24: Retrieval connection failure translated

    with patch(
        "app.transaction_manager.get_connection",
        side_effect=sqlite3.OperationalError(
            "Connection failure"
        )
    ):

        assert expect_error(
            AddressDatabaseError,
            get_default_address,
            user1
        )

    report("Retrieval connection failure translated")


    # Test 25: Switching connection failure translated

    with patch(
        "app.transaction_manager.get_connection",
        side_effect=sqlite3.OperationalError(
            "Connection failure"
        )
    ):

        assert expect_error(
            AddressDatabaseError,
            set_default_address,
            user1,
            home["id"]
        )

    report("Switching connection failure translated")


    # Test 26: Switching failure rollback

    before = get_addresses(user1)

    with patch(
        "app.address_service.enrich_address_with_delivery_support",
        side_effect=RuntimeError(
            "Response generation failed"
        )
    ):

        assert expect_error(
            RuntimeError,
            set_default_address,
            user1,
            home["id"]
        )

    assert get_addresses(user1) == before

    report("Default switching failure rolled back")


    # Test 27: Successful recovery after failure

    result = set_default_address(
        user1,
        home["id"]
    )

    assert result["is_default"] is True

    assert count_default_addresses(user1) == 1

    report("Successful recovery after failure")


    # Test 28: Database integrity

    with database_transaction() as conn:

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

        assert conn.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0] == 1

    report("Database integrity verified")


    assert passed == 28

    return passed


# Execute tests inside isolated temporary database

def run_tests():

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory(
        prefix="twiggy_transaction_safety_"
    ) as temp_directory:

        temporary_db_path = (
            Path(temp_directory)
            / "transaction_safety.db"
        )


        with patch.object(
            database,
            "DB_PATH",
            temporary_db_path
        ):

            create_users_table()

            create_customer_profile_tables()

            passed = run_transaction_tests()


    # Test 29: Temporary database cleanup

    assert database.DB_PATH == original_db_path

    assert not temporary_db_path.exists()

    assert not Path(temp_directory).exists()

    passed += 1

    print("PASS 29: Temporary database cleaned")


    # Test 30: Original database unchanged

    assert calculate_database_hash(
        original_db_path
    ) == original_hash

    passed += 1

    print("PASS 30: Original database unchanged")


    assert passed == 30

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} TRANSACTION SAFETY TESTS PASSED"
    )

    print("=" * 60)


# Execute tests directly

if __name__ == "__main__":

    run_tests()