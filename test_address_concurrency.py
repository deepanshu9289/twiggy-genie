
import tempfile

from pathlib import Path
from uuid import uuid4
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor

from app import database

from app.database import (
    get_connection,
    create_users_table,
    create_customer_profile_tables,
)

from app.address_service import (
    add_address,
    get_addresses,
    get_default_address,
    set_default_address,
)

from app.profile_service import (
    get_customer_profile,
    get_customer_profile_with_address,
    update_customer_profile_partial,
)


TEST_COUNT = 0


def check(condition, message):

    global TEST_COUNT

    if not condition:
        raise AssertionError(message)

    TEST_COUNT += 1

    print(f"PASS {TEST_COUNT}: {message}")


def run_parallel(*operations):

    barrier = Barrier(
        len(operations),
        timeout=15
    )

    def execute(operation):

        barrier.wait()

        return operation()

    with ThreadPoolExecutor(
        max_workers=len(operations)
    ) as executor:

        futures = [
            executor.submit(execute, operation)
            for operation in operations
        ]

        return [
            future.result(timeout=30)
            for future in futures
        ]


def create_customer():

    user_id = str(uuid4())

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
                "Temporary Test Customer",
                f"{user_id}@example.com",
                "temporary-test-placeholder",
                1,
            )
        )

        conn.commit()

    finally:
        conn.close()

    return user_id


def create_sample_address(label, city="Delhi"):

    address = {
        "label": label,
        "recipient_name": "Test Customer",
        "phone": "+919876543210",
        "address_line1": "House 123 Main Road",
        "address_line2": "Second Floor",
        "landmark": "Near Central Park",
        "city": "Delhi",
        "state": "Delhi",
        "postal_code": "110001",
        "latitude": 28.6139,
        "longitude": 77.2090,
    }

    if city == "Mumbai":

        address.update({
            "city": "Mumbai",
            "state": "Maharashtra",
            "postal_code": "400001",
            "latitude": 18.9388,
            "longitude": 72.8354,
        })

    return address


def count_default_addresses(user_id):

    result = get_addresses(user_id)

    return sum(
        1
        for address in result["addresses"]
        if address["is_default"]
    )


def run_tests(temporary_path):

    print("\nTEST 1: Database connection configuration\n")

    conn = get_connection()

    try:

        actual_path = Path(
            conn.execute(
                "PRAGMA database_list"
            ).fetchone()[2]
        ).resolve()

        check(
            actual_path == temporary_path.resolve(),
            "Connection redirected to temporary database"
        )

        timeout = conn.execute(
            "PRAGMA busy_timeout"
        ).fetchone()[0]

        check(
            timeout > 0,
            "SQLite busy timeout enabled"
        )

        check(
            conn.execute(
                "PRAGMA foreign_keys"
            ).fetchone()[0] == 1,
            "Foreign key enforcement enabled"
        )

    finally:
        conn.close()

    create_users_table()
    create_customer_profile_tables()

    customer_a = create_customer()
    customer_b = create_customer()

    print("\nTEST 2: Concurrent address creation\n")

    home, office = run_parallel(

        lambda: add_address(
            customer_a,
            create_sample_address("Home")
        ),

        lambda: add_address(
            customer_a,
            create_sample_address("Office", "Mumbai")
        )
    )

    addresses = get_addresses(customer_a)

    check(
        addresses["total_addresses"] == 2,
        "Both concurrent addresses created"
    )

    check(
        home["id"] != office["id"],
        "Unique address IDs generated"
    )

    check(
        count_default_addresses(customer_a) == 1,
        "Exactly one default address after concurrent creation"
    )

    check(
        all(
            address["user_id"] == customer_a
            for address in addresses["addresses"]
        ),
        "Concurrent address ownership preserved"
    )

    customer_b_address = add_address(
        customer_b,
        create_sample_address("Home")
    )

    check(
        get_default_address(customer_b)["id"]
        == customer_b_address["id"],
        "Second customer default address initialized"
    )

    print("\nTEST 3: Concurrent default address switching\n")

    for index in range(5):

        run_parallel(

            lambda: set_default_address(
                customer_a,
                home["id"]
            ),

            lambda: set_default_address(
                customer_a,
                office["id"]
            )
        )

        check(
            count_default_addresses(customer_a) == 1,
            f"Exactly one default address in round {index + 1}"
        )

        current_default = get_default_address(customer_a)

        check(
            current_default["id"] in {
                home["id"],
                office["id"],
            },
            f"Valid default address in round {index + 1}"
        )

    print("\nTEST 4: Profile and address concurrency\n")

    get_customer_profile(customer_a)

    _, _, context = run_parallel(

        lambda: update_customer_profile_partial(
            customer_a,
            {"min_rating": 4.25}
        ),

        lambda: set_default_address(
            customer_a,
            office["id"]
        ),

        lambda: get_customer_profile_with_address(
            customer_a
        )
    )

    check(
        context["user_id"] == customer_a,
        "Correct customer context retrieved"
    )

    check(
        context["default_address"]["user_id"]
        == customer_a,
        "Context address ownership preserved"
    )

    check(
        context["effective_city"]
        == context["default_address"]["city"],
        "Consistent delivery city during concurrent operations"
    )

    check(
        context["eta_available"] is True,
        "ETA availability preserved"
    )

    check(
        get_customer_profile(customer_a)["min_rating"]
        == 4.25,
        "Concurrent profile preference preserved"
    )

    check(
        get_default_address(customer_b)["id"]
        == customer_b_address["id"],
        "Other customer's default address unchanged"
    )

    print("\nTEST 5: Final database verification\n")

    conn = get_connection()

    try:

        check(
            conn.execute(
                "PRAGMA integrity_check"
            ).fetchone()[0] == "ok",
            "Database integrity verified"
        )

        check(
            len(
                conn.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall()
            ) == 0,
            "No foreign key violations"
        )

        duplicate_defaults = conn.execute(
            """
            SELECT user_id
            FROM customer_addresses
            WHERE is_default = 1
            GROUP BY user_id
            HAVING COUNT(*) > 1
            """
        ).fetchall()

        check(
            len(duplicate_defaults) == 0,
            "No duplicate default addresses"
        )

    finally:
        conn.close()


def main():

    original_database_path = database.DB_PATH

    with tempfile.TemporaryDirectory(
        prefix="twiggy_address_concurrency_"
    ) as directory:

        temporary_path = Path(directory) / "test.db"

        try:

            database.DB_PATH = temporary_path

            run_tests(temporary_path)

        finally:

            database.DB_PATH = original_database_path

        check(
            database.DB_PATH == original_database_path,
            "Original database path restored"
        )

    check(
        not temporary_path.exists(),
        "Temporary database removed"
    )

    print("\n" + "=" * 70)

    print(
        f"ALL {TEST_COUNT} ADDRESS CONCURRENCY TESTS PASSED"
    )

    print("=" * 70)


if __name__ == "__main__":

    main()
