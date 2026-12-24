import sqlite3
import hashlib

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from unittest.mock import patch
from threading import Barrier, Event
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
    set_default_address,
    update_address,
    delete_address,
    repair_missing_default_addresses,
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


# Execute operations concurrently

def run_concurrent_operations(operations):

    barrier = Barrier(len(operations))


    def execute_operation(operation):

        barrier.wait(timeout=10)

        return operation()


    with ThreadPoolExecutor(
        max_workers=len(operations)
    ) as executor:

        futures = [
            executor.submit(
                execute_operation,
                operation
            )
            for operation in operations
        ]

        return [
            future.result(timeout=60)
            for future in futures
        ]


# Verify customer default address invariant

def verify_customer_default(user_id):

    result = get_addresses(user_id)

    addresses = result["addresses"]

    defaults = [
        address
        for address in addresses
        if address["is_default"] is True
    ]


    if not addresses:

        assert len(defaults) == 0

        assert get_default_address(
            user_id
        ) is None

    else:

        assert len(defaults) == 1

        assert addresses[0]["id"] == (
            defaults[0]["id"]
        )

        assert get_default_address(
            user_id
        ) == defaults[0]

    return True


# Run concurrency tests

def run_concurrency_tests():

    passed = 0


    def report(message):

        nonlocal passed

        passed += 1

        print(f"PASS {passed}: {message}")


    # Create temporary customers

    user1 = str(uuid4())
    user2 = str(uuid4())
    user3 = str(uuid4())
    user4 = str(uuid4())
    user5 = str(uuid4())
    user6 = str(uuid4())


    for user_id in [
        user1,
        user2,
        user3,
        user4,
        user5,
        user6
    ]:

        create_test_customer(user_id)


    # -----------------------------------
    # Concurrent address creation
    # -----------------------------------

    labels = [
        "Home",
        "Office",
        "College",
        "Gym",
        "Hostel",
        "Other",
        "School",
        "PG"
    ]


    operations = [

        lambda label=label: add_address(
            user1,
            create_address_input(label)
        )

        for label in labels
    ]


    created = run_concurrent_operations(
        operations
    )


    # Test 1

    assert len(created) == 8

    report("Eight concurrent addresses created")


    # Test 2

    address_ids = [
        address["id"]
        for address in created
    ]

    assert len(set(address_ids)) == 8

    report("Concurrent address identifiers unique")


    # Test 3

    assert count_customer_addresses(
        user1
    ) == 8

    report("All concurrent addresses persisted")


    # Test 4

    assert count_default_addresses(
        user1
    ) == 1

    report("Exactly one automatic default created")


    # Test 5

    assert sum(
        address["is_default"]
        for address in created
    ) == 1

    report("Concurrent creation responses consistent")


    # -----------------------------------
    # Concurrent default switching
    # -----------------------------------

    operations = [

        lambda address_id=address_id: (
            set_default_address(
                user1,
                address_id
            )
        )

        for address_id in address_ids
    ]


    switched = run_concurrent_operations(
        operations
    )


    # Test 6

    assert len(switched) == 8

    report("Eight concurrent default switches completed")


    # Test 7

    assert all(
        address["is_default"] is True
        for address in switched
    )

    report("Default switching responses verified")


    # Test 8

    assert count_default_addresses(
        user1
    ) == 1

    report("Concurrent switching preserves uniqueness")


    # Test 9

    assert verify_customer_default(user1)

    assert count_customer_addresses(
        user1
    ) == 8

    report("Final default and saved addresses consistent")


    # -----------------------------------
    # Concurrent default retrieval
    # -----------------------------------

    operations = [

        lambda: get_default_address(user1)

        for _ in range(8)
    ]


    retrieved = run_concurrent_operations(
        operations
    )


    # Test 10

    assert len(retrieved) == 8

    assert all(
        address is not None
        for address in retrieved
    )

    report("Concurrent default retrieval successful")


    # Test 11

    assert all(
        address == retrieved[0]
        for address in retrieved
    )

    report("Concurrent read responses consistent")


    # Test 12

    operations = [

        lambda: get_default_address(user1),

        lambda: set_default_address(
            user1,
            address_ids[0]
        ),

        lambda: get_default_address(user1),

        lambda: set_default_address(
            user1,
            address_ids[1]
        )
    ]

    results = run_concurrent_operations(
        operations
    )

    assert all(
        address["is_default"] is True
        and address["user_id"] == user1
        and address["id"] in address_ids
        for address in results
    )

    assert verify_customer_default(user1)

    report("Concurrent reads and writes remain consistent")


    # -----------------------------------
    # Concurrent address deletion
    # -----------------------------------

    deletion_ids = address_ids[:6]


    operations = [

        lambda address_id=address_id: (
            delete_address(
                user1,
                address_id
            )
        )

        for address_id in deletion_ids
    ]


    deleted = run_concurrent_operations(
        operations
    )


    # Test 13

    assert len(deleted) == 6

    assert all(
        result["deleted"] is True
        for result in deleted
    )

    report("Six concurrent deletions completed")


    # Test 14

    assert count_customer_addresses(
        user1
    ) == 2

    report("Remaining address count correct")


    # Test 15

    assert count_default_addresses(
        user1
    ) == 1

    assert verify_customer_default(user1)

    report("Default replacement remains unique")


    # Test 16

    for address_id in deletion_ids:

        assert expect_error(
            AddressNotFoundError,
            get_address_by_id,
            user1,
            address_id
        )

    report("All deleted addresses unavailable")


    # -----------------------------------
    # Mixed creation and deletion
    # -----------------------------------

    home2 = add_address(
        user2,
        create_address_input("Home")
    )

    office2 = add_address(
        user2,
        create_address_input("Office")
    )


    operations = [

        lambda: delete_address(
            user2,
            home2["id"]
        ),

        lambda: add_address(
            user2,
            create_address_input("College")
        ),

        lambda: add_address(
            user2,
            create_address_input("Gym")
        ),

        lambda: delete_address(
            user2,
            office2["id"]
        )
    ]


    mixed_results = run_concurrent_operations(
        operations
    )


    # Test 17

    assert len(mixed_results) == 4

    assert mixed_results[0]["deleted"] is True

    assert mixed_results[3]["deleted"] is True

    report("Mixed creation and deletion successful")


    # Test 18

    assert count_customer_addresses(
        user2
    ) == 2

    report("Mixed operation address count correct")


    # Test 19

    assert verify_customer_default(user2)

    report("Mixed operations preserve valid default")


    # -----------------------------------
    # Mixed switching and deletion
    # -----------------------------------

    home3 = add_address(
        user3,
        create_address_input("Home")
    )

    office3 = add_address(
        user3,
        create_address_input("Office")
    )


    def switch_deleted_address():

        try:

            result = set_default_address(
                user3,
                home3["id"]
            )

            return {
                "status": "success",
                "address": result
            }

        except AddressNotFoundError:

            return {
                "status": "not_found"
            }


    operations = [

        switch_deleted_address,

        lambda: delete_address(
            user3,
            home3["id"]
        )
    ]


    race_results = run_concurrent_operations(
        operations
    )


    # Test 20

    assert race_results[0]["status"] in {
        "success",
        "not_found"
    }

    assert race_results[1]["deleted"] is True

    report("Switch and delete race handled correctly")


    # Test 21

    assert count_customer_addresses(
        user3
    ) == 1

    assert get_default_address(
        user3
    )["id"] == office3["id"]

    report("Remaining address becomes default")


    # Test 22

    assert verify_customer_default(user3)

    assert expect_error(
        AddressNotFoundError,
        get_address_by_id,
        user3,
        home3["id"]
    )

    report("Deleted address cannot remain default")


    # -----------------------------------
    # Concurrent maintenance repair
    # -----------------------------------

    home4 = add_address(
        user4,
        create_address_input("Home")
    )


    conn = get_connection()

    try:

        conn.execute(
            """
            UPDATE customer_addresses
            SET is_default = 0
            WHERE user_id = ?
            """,
            (user4,)
        )

        conn.commit()

    finally:

        conn.close()


    operations = [

        repair_missing_default_addresses,

        repair_missing_default_addresses,

        repair_missing_default_addresses,

        lambda: add_address(
            user4,
            create_address_input("Office")
        )
    ]


    repair_results = run_concurrent_operations(
        operations
    )


    # Test 23

    assert len(repair_results) == 4

    assert all(
        result["remaining_missing_defaults"] == 0
        for result in repair_results[:3]
    )

    report("Concurrent maintenance operations completed")


    # Test 24

    assert sum(
        result["customers_repaired"]
        for result in repair_results[:3]
    ) in {0, 1}

    report("Missing default repaired at most once")


    # Test 25

    assert count_customer_addresses(
        user4
    ) == 2

    assert verify_customer_default(user4)

    report("Maintenance and creation remain consistent")


    # -----------------------------------
    # Concurrent customer isolation
    # -----------------------------------

    operations = [

        lambda: add_address(
            user5,
            create_address_input("Home")
        ),

        lambda: add_address(
            user6,
            create_address_input("Home")
        ),

        lambda: add_address(
            user5,
            create_address_input("Office")
        ),

        lambda: add_address(
            user6,
            create_address_input("Office")
        )
    ]


    isolation_results = run_concurrent_operations(
        operations
    )


    # Test 26

    assert count_customer_addresses(
        user5
    ) == 2

    assert count_customer_addresses(
        user6
    ) == 2

    report("Concurrent customer records isolated")


    # Test 27

    assert verify_customer_default(user5)

    assert verify_customer_default(user6)

    assert get_default_address(
        user5
    )["id"] != get_default_address(
        user6
    )["id"]

    report("Independent concurrent defaults maintained")


    # Test 28

    foreign_id = get_default_address(
        user6
    )["id"]


    def attempt_foreign_selection():

        return expect_error(
            AddressNotFoundError,
            set_default_address,
            user5,
            foreign_id
        )


    operations = [

        attempt_foreign_selection,

        lambda: get_default_address(user5),

        lambda: get_default_address(user6)
    ]


    results = run_concurrent_operations(
        operations
    )

    assert results[0] is True

    assert results[1]["user_id"] == user5

    assert results[2]["user_id"] == user6

    report("Concurrent ownership protection verified")


    # -----------------------------------
    # Database lock handling
    # -----------------------------------

    # Test 29

    conn = get_connection()

    try:

        assert conn.execute(
            "PRAGMA busy_timeout"
        ).fetchone()[0] == 15000

        assert conn.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0] == 1

    finally:

        conn.close()

    report("Database timeout configuration verified")


    # Test 30: Competing write succeeds
    # after the first writer releases its lock

    attempted = Event()

    lock_conn = get_connection()

    try:

        lock_conn.execute(
            "BEGIN IMMEDIATE"
        )


        def waiting_writer():

            attempted.set()

            return add_address(
                user5,
                create_address_input("Gym")
            )


        with ThreadPoolExecutor(
            max_workers=1
        ) as executor:

            future = executor.submit(
                waiting_writer
            )

            try:

                assert attempted.wait(
                    timeout=5
                )

            finally:

                lock_conn.commit()


            result = future.result(
                timeout=30
            )

        assert result["user_id"] == user5

    finally:

        lock_conn.close()

    report("Competing write succeeds after lock release")


    # Test 31: Controlled lock timeout

    lock_conn = get_connection()

    competing_conn = None

    try:

        lock_conn.execute(
            "BEGIN IMMEDIATE"
        )

        competing_conn = get_connection()

        competing_conn.execute(
            "PRAGMA busy_timeout = 100"
        )

        try:

            competing_conn.execute(
                "BEGIN IMMEDIATE"
            )

        except sqlite3.OperationalError as error:

            assert "locked" in str(
                error
            ).lower()

        else:

            raise AssertionError(
                "Competing write unexpectedly succeeded."
            )

    finally:

        if competing_conn is not None:

            competing_conn.close()

        lock_conn.rollback()

        lock_conn.close()

    assert verify_customer_default(user5)

    report("Controlled lock timeout handled safely")


    # -----------------------------------
    # Final database integrity
    # -----------------------------------

    # Test 32

    for user_id in [
        user1,
        user2,
        user3,
        user4,
        user5,
        user6
    ]:

        assert verify_customer_default(
            user_id
        )

    report("All customer default invariants verified")


    # Test 33

    conn = get_connection()

    try:

        duplicates = conn.execute(
            """
            SELECT user_id
            FROM customer_addresses
            WHERE is_default = 1
            GROUP BY user_id
            HAVING COUNT(*) > 1
            """
        ).fetchall()

        missing = conn.execute(
            """
            SELECT user_id
            FROM customer_addresses
            GROUP BY user_id
            HAVING SUM(is_default) = 0
            """
        ).fetchall()

        assert duplicates == []

        assert missing == []

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

    finally:

        conn.close()

    report("Global database integrity verified")


    assert passed == 33

    return passed


# Run tests inside isolated temporary database

def run_tests():

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory(
        prefix="twiggy_default_concurrency_"
    ) as temp_directory:

        temporary_db_path = (
            Path(temp_directory)
            / "default_concurrency.db"
        )


        with patch.object(
            database,
            "DB_PATH",
            temporary_db_path
        ):

            create_users_table()

            create_customer_profile_tables()

            passed = run_concurrency_tests()


    # Test 34: Temporary database cleanup

    assert database.DB_PATH == original_db_path

    assert not temporary_db_path.exists()

    assert not Path(temp_directory).exists()

    passed += 1

    print("PASS 34: Temporary database cleaned")


    # Test 35: Original database unchanged

    assert calculate_database_hash(
        original_db_path
    ) == original_hash

    passed += 1

    print("PASS 35: Original database unchanged")


    assert passed == 35

    print("\n" + "=" * 60)

    print(
        f"ALL {passed} DEFAULT ADDRESS CONCURRENCY TESTS PASSED"
    )

    print("=" * 60)


# Execute tests directly

if __name__ == "__main__":

    run_tests()