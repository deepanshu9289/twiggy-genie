
import sqlite3
import tempfile

from pathlib import Path
from uuid import uuid4
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from app import transaction_manager
from app.profile_service import (
    get_customer_profile,
    update_customer_profile_partial,
)


TEST_COUNT = 0


def check(condition, message):

    global TEST_COUNT

    if not condition:
        raise AssertionError(message)

    TEST_COUNT += 1

    print(f"PASS {TEST_COUNT}: {message}")


def run_tests(database_path):

    def get_test_connection():

        conn = sqlite3.connect(
            database_path,
            timeout=15.0
        )

        conn.row_factory = sqlite3.Row

        conn.execute("PRAGMA foreign_keys = ON")

        conn.execute("PRAGMA busy_timeout = 15000")

        return conn

    # Create isolated test database.

    conn = get_test_connection()

    try:

        conn.executescript("""
            CREATE TABLE users (
                id TEXT PRIMARY KEY,
                is_active INTEGER NOT NULL
            );

            CREATE TABLE customer_profiles (
                user_id TEXT PRIMARY KEY,
                preferred_city TEXT,
                diet TEXT,
                allergens TEXT,
                disliked_ingredients TEXT,
                jain_only INTEGER,
                max_spice INTEGER,
                preferred_budget REAL,
                min_rating REAL,
                preferred_platform TEXT,

                created_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                updated_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
            );
        """)

        customer_a = str(uuid4())
        customer_b = str(uuid4())

        conn.executemany(
            """
            INSERT INTO users (id, is_active)
            VALUES (?, 1)
            """,
            [
                (customer_a,),
                (customer_b,),
            ]
        )

        conn.commit()

    finally:
        conn.close()

    # Redirect transaction manager to isolated DB.

    with patch.object(
        transaction_manager,
        "get_connection",
        side_effect=get_test_connection
    ):

        print("\nTEST 1: Concurrent profile initialization\n")

        barrier = Barrier(8, timeout=15)

        def initialize_profile():

            barrier.wait()

            return get_customer_profile(customer_a)

        with ThreadPoolExecutor(max_workers=8) as pool:

            futures = [
                pool.submit(initialize_profile)
                for _ in range(8)
            ]

            profiles = [
                future.result(timeout=30)
                for future in futures
            ]

        check(
            len(profiles) == 8,
            "All concurrent requests completed"
        )

        check(
            all(
                profile["user_id"] == customer_a
                for profile in profiles
            ),
            "All requests returned correct customer"
        )

        check(
            all(
                profile == profiles[0]
                for profile in profiles
            ),
            "All requests returned consistent profile"
        )

        conn = get_test_connection()

        try:

            count = conn.execute(
                """
                SELECT COUNT(*)
                FROM customer_profiles
                WHERE user_id = ?
                """,
                (customer_a,)
            ).fetchone()[0]

            check(
                count == 1,
                "Duplicate profile initialization prevented"
            )

        finally:
            conn.close()

        print("\nTEST 2: Concurrent preference updates\n")

        barrier = Barrier(2, timeout=15)

        def update_spice():

            barrier.wait()

            return update_customer_profile_partial(
                customer_a,
                {"max_spice": 2}
            )

        def update_rating():

            barrier.wait()

            return update_customer_profile_partial(
                customer_a,
                {"min_rating": 4.25}
            )

        with ThreadPoolExecutor(max_workers=2) as pool:

            future_a = pool.submit(update_spice)
            future_b = pool.submit(update_rating)

            future_a.result(timeout=30)
            future_b.result(timeout=30)

        profile = get_customer_profile(customer_a)

        check(
            profile["max_spice"] == 2,
            "Concurrent spice preference preserved"
        )

        check(
            profile["min_rating"] == 4.25,
            "Concurrent rating preference preserved"
        )

        print("\nTEST 3: Repeated concurrent updates\n")

        for index in range(10):

            barrier = Barrier(2, timeout=15)

            spice = 3 if index % 2 == 0 else 2

            rating = 4.50 if index % 2 == 0 else 4.25

            def change_spice():

                barrier.wait()

                return update_customer_profile_partial(
                    customer_a,
                    {"max_spice": spice}
                )

            def change_rating():

                barrier.wait()

                return update_customer_profile_partial(
                    customer_a,
                    {"min_rating": rating}
                )

            with ThreadPoolExecutor(max_workers=2) as pool:

                first = pool.submit(change_spice)
                second = pool.submit(change_rating)

                first.result(timeout=30)
                second.result(timeout=30)

            profile = get_customer_profile(customer_a)

            check(
                profile["max_spice"] == spice
                and profile["min_rating"] == rating,
                f"No lost preference updates in round {index + 1}"
            )

        print("\nTEST 4: Cross-customer concurrency\n")

        get_customer_profile(customer_b)

        barrier = Barrier(2, timeout=15)

        def update_customer_a():

            barrier.wait()

            return update_customer_profile_partial(
                customer_a,
                {"max_spice": 1}
            )

        def update_customer_b():

            barrier.wait()

            return update_customer_profile_partial(
                customer_b,
                {"max_spice": 5}
            )

        with ThreadPoolExecutor(max_workers=2) as pool:

            first = pool.submit(update_customer_a)
            second = pool.submit(update_customer_b)

            first.result(timeout=30)
            second.result(timeout=30)

        check(
            get_customer_profile(customer_a)["max_spice"] == 1,
            "Customer A preferences isolated"
        )

        check(
            get_customer_profile(customer_b)["max_spice"] == 5,
            "Customer B preferences isolated"
        )

        print("\nTEST 5: Transaction rollback\n")

        previous_profile = get_customer_profile(customer_a)

        try:

            with transaction_manager.database_transaction(
                write=True
            ) as conn:

                conn.execute(
                    """
                    UPDATE customer_profiles
                    SET max_spice = 4
                    WHERE user_id = ?
                    """,
                    (customer_a,)
                )

                raise RuntimeError("Intentional rollback")

        except RuntimeError as error:

            check(
                str(error) == "Intentional rollback",
                "Original exception preserved"
            )

        check(
            get_customer_profile(customer_a) == previous_profile,
            "Unsuccessful transaction fully rolled back"
        )

        result = update_customer_profile_partial(
            customer_a,
            {"max_spice": 3}
        )

        check(
            result["max_spice"] == 3,
            "Database writable after transaction rollback"
        )

        print("\nTEST 6: Database integrity\n")

        conn = get_test_connection()

        try:

            check(
                conn.execute(
                    "PRAGMA integrity_check"
                ).fetchone()[0] == "ok",
                "Temporary database integrity verified"
            )

            check(
                len(
                    conn.execute(
                        "PRAGMA foreign_key_check"
                    ).fetchall()
                ) == 0,
                "No foreign key violations"
            )

            check(
                conn.execute(
                    "SELECT COUNT(*) FROM customer_profiles"
                ).fetchone()[0] == 2,
                "Expected profile count verified"
            )

            check(
                conn.execute(
                    "SELECT COUNT(*) FROM users"
                ).fetchone()[0] == 2,
                "Expected customer count verified"
            )

        finally:
            conn.close()


def main():

    with tempfile.TemporaryDirectory(
        prefix="twiggy_concurrency_"
    ) as directory:

        database_path = Path(directory) / "test.db"

        run_tests(database_path)

    check(
        not database_path.exists(),
        "Temporary database removed"
    )

    print("\n" + "=" * 70)

    print(
        f"ALL {TEST_COUNT} PROFILE CONCURRENCY TESTS PASSED"
    )

    print("=" * 70)


if __name__ == "__main__":

    main()
