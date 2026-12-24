
import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import sys

from pathlib import Path

from tempfile import TemporaryDirectory

import app.database as database


PROJECT_ROOT = Path(__file__).resolve().parent

EXPECTED_PROFILE_SUITES = 45

EXPECTED_PROFILE_CHECKS = 2353

EXPECTED_COMMERCE_TESTS = 105

EXPECTED_MCP_TESTS = 105


COMMERCE_TEST_MODULES = (
    "test_cart_service",
    "test_cart_api",
    "test_order_preview",
    "test_order_placement",
    "test_order_tracking"
)


MCP_TEST_MODULES = (
    "test_mcp_security",
    "test_mcp_catalog",
    "test_mcp_cart",
    "test_mcp_orders",
    "test_evaluation_token",
    "test_mcp_transport",
    "test_mcp_transport_security",
    "test_mcp_live_client"
)


STANDALONE_TEST_MODULES = (
    COMMERCE_TEST_MODULES + MCP_TEST_MODULES
)


REQUIRED_TABLES = {
    "restaurants",
    "dishes",
    "users",
    "customer_profiles",
    "customer_addresses",
    "carts",
    "cart_items",
    "order_confirmations",
    "orders",
    "order_items",
    "order_status_events",
    "evaluation_customers"
}


# ==========================================
# DATABASE HASH VERIFICATION
# ==========================================


def calculate_file_hash(path):

    if not path.exists():

        return None

    digest = hashlib.sha256()

    with path.open("rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b""
        ):

            digest.update(chunk)

    return digest.hexdigest()


def capture_database_hashes(path):

    return {
        "database": calculate_file_hash(path),

        "wal": calculate_file_hash(
            Path(str(path) + "-wal")
        ),

        "journal": calculate_file_hash(
            Path(str(path) + "-journal")
        )
    }


# ==========================================
# READ-ONLY DATABASE BACKUP
# ==========================================


def create_database_snapshot(
    original,
    destination
):

    destination.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    source = sqlite3.connect(
        original.as_uri() + "?mode=ro",
        uri=True
    )

    target = None

    try:

        target = sqlite3.connect(
            destination
        )

        source.backup(target)

        target.commit()

    finally:

        if target is not None:

            target.close()

        source.close()


# ==========================================
# DATABASE INTEGRITY
# ==========================================


def verify_database(path):

    conn = sqlite3.connect(
        path.as_uri() + "?mode=ro",
        uri=True
    )

    try:

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        if integrity != [("ok",)]:

            raise RuntimeError(
                "SQLite integrity verification failed."
            )

        print("PASS: SQLite database integrity")

        if conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall():

            raise RuntimeError(
                "Foreign key verification failed."
            )

        print("PASS: Foreign key integrity")

        tables = {
            row[0]
            for row in conn.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            )
        }

        missing = REQUIRED_TABLES - tables

        if missing:

            raise RuntimeError(
                "Missing tables: "
                + ", ".join(sorted(missing))
            )

        print("PASS: All required database tables")

        restaurants = conn.execute(
            "SELECT COUNT(*) FROM restaurants"
        ).fetchone()[0]

        dishes = conn.execute(
            "SELECT COUNT(*) FROM dishes"
        ).fetchone()[0]

        if restaurants != 120 or dishes != 3000:

            raise RuntimeError(
                "Original competition dataset counts changed."
            )

        print(
            "PASS: Original dataset preserved "
            "(120 restaurants, 3000 dishes)"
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

        if duplicate_defaults:

            raise RuntimeError(
                "Duplicate default addresses detected."
            )

        print("PASS: Default address uniqueness")

        missing_defaults = conn.execute(
            """
            SELECT user_id

            FROM customer_addresses

            GROUP BY user_id

            HAVING SUM(
                CASE
                    WHEN is_default = 1 THEN 1
                    ELSE 0
                END
            ) = 0
            """
        ).fetchall()

        if missing_defaults:

            raise RuntimeError(
                "Customer with addresses has no default."
            )

        print("PASS: Default address availability")

        invalid_confirmations = conn.execute(
            """
            SELECT o.id

            FROM orders AS o

            LEFT JOIN order_confirmations AS c
                ON o.confirmation_id = c.id
                AND o.user_id = c.user_id

            WHERE c.id IS NULL
            OR c.used_at IS NULL
            OR c.total_price != o.total_price
            """
        ).fetchall()

        if invalid_confirmations:

            raise RuntimeError(
                "Invalid order confirmations detected."
            )

        print("PASS: Order confirmation ownership")

        invalid_totals = conn.execute(
            """
            SELECT
                o.id

            FROM orders AS o

            LEFT JOIN order_items AS i
                ON o.id = i.order_id

            GROUP BY o.id

            HAVING
                COUNT(i.dish_id) = 0

                OR COALESCE(
                    SUM(i.quantity * i.unit_price),
                    0
                ) != o.total_price
            """
        ).fetchall()

        if invalid_totals:

            raise RuntimeError(
                "Invalid historical order totals detected."
            )

        print("PASS: Historical order price integrity")

        orders = conn.execute(
            """
            SELECT id, status
            FROM orders
            """
        ).fetchall()

        allowed_transitions = {
            "PLACED": {
                "ACCEPTED",
                "CANCELLED"
            },

            "ACCEPTED": {
                "PREPARING",
                "CANCELLED"
            },

            "PREPARING": {
                "OUT_FOR_DELIVERY"
            },

            "OUT_FOR_DELIVERY": {
                "DELIVERED"
            },

            "DELIVERED": set(),

            "CANCELLED": set()
        }

        for order_id, current_status in orders:

            events = [
                row[0]
                for row in conn.execute(
                    """
                    SELECT status

                    FROM order_status_events

                    WHERE order_id = ?

                    ORDER BY id
                    """,
                    (order_id,)
                )
            ]

            if (
                not events
                or events[0] != "PLACED"
                or events[-1] != current_status
            ):

                raise RuntimeError(
                    "Order lifecycle history is inconsistent."
                )

            for previous, following in zip(
                events,
                events[1:]
            ):

                if following not in allowed_transitions.get(
                    previous,
                    set()
                ):

                    raise RuntimeError(
                        "Invalid order lifecycle transition."
                    )

        print("PASS: Order lifecycle history integrity")

        required_triggers = {
            "trg_cart_item_insert",
            "trg_cart_item_update",
            "trg_cart_item_delete"
        }

        triggers = {
            row[0]
            for row in conn.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'trigger'
                """
            )
        }

        if not required_triggers.issubset(
            triggers
        ):

            raise RuntimeError(
                "Cart revision triggers are missing."
            )

        print("PASS: Cart revision triggers")

    finally:

        conn.close()


# ==========================================
# ISOLATED PROJECT
# ==========================================


def create_isolated_project(
    original_database,
    isolated_project
):

    relative_database = (
        original_database.relative_to(
            PROJECT_ROOT
        )
    )

    shutil.copytree(
        PROJECT_ROOT,
        isolated_project,

        ignore=shutil.ignore_patterns(
            ".git",
            ".venv",
            "venv",
            "node_modules",
            "__pycache__",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
            "*.pyc",
            "*.db",
            "*.db-*",
            "*.sqlite",
            "*.sqlite-*",
            "*.sqlite3",
            "*.sqlite3-*"
        )
    )

    isolated_database = (
        isolated_project
        / relative_database
    )

    create_database_snapshot(
        original_database,
        isolated_database
    )

    print(
        "PASS: Isolated project and database created"
    )

    return isolated_database


# ==========================================
# STREAM SUBPROCESS OUTPUT
# ==========================================


def run_python(
    arguments,
    isolated_project
):

    environment = os.environ.copy()

    environment.pop(
        "PYTHONOPTIMIZE",
        None
    )

    environment["PYTHONUNBUFFERED"] = "1"
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"

    environment["PYTHONPATH"] = str(
        isolated_project
    )

    output_lines = []

    with subprocess.Popen(
        [
            sys.executable,
            "-u",
            *arguments
        ],

        cwd=isolated_project,

        env=environment,

        stdout=subprocess.PIPE,

        stderr=subprocess.STDOUT,

        text=True,

        encoding="utf-8",

        errors="replace",

        bufsize=1
    ) as process:

        if process.stdout is None:

            raise RuntimeError(
                "Unable to read regression output."
            )

        for line in process.stdout:

            print(
                line,
                end="",
                flush=True
            )

            output_lines.append(line)

        return_code = process.wait()

    if return_code != 0:

        raise RuntimeError(
            f"Regression subprocess exited "
            f"with code {return_code}."
        )

    return "".join(output_lines)


# ==========================================
# PROFILE REGRESSION
# ==========================================


def run_profile_regression(
    isolated_project
):

    print("\n" + "=" * 70)

    print("PHASE 1 — PROFILE REGRESSION")

    print("=" * 70)

    excluded_files = [
        module + ".py"
        for module in STANDALONE_TEST_MODULES
    ]

    child_code = f"""
import run_profile_regression as regression

excluded = {excluded_files!r}

original_discovery = regression.discover_test_files

suites = [
    path
    for path in original_discovery()
    if path.name not in excluded
]

if len(suites) != {EXPECTED_PROFILE_SUITES}:

    raise RuntimeError(
        "Unexpected profile regression suite count: "
        + str(len(suites))
    )

regression.discover_test_files = lambda: suites

regression.run_regression()
"""

    output = run_python(
        ["-c", child_code],
        isolated_project
    )

    if (
        "ALL PROFILE REGRESSION SUITES PASSED"
        not in output

        or "FINAL PROFILE VERIFICATION PASSED"
        not in output
    ):

        raise RuntimeError(
            "Profile regression did not pass."
        )

    matches = re.findall(
        r"Total individual tests reported passed:\s*(\d+)",
        output
    )

    if not matches:

        raise RuntimeError(
            "Profile test count not found."
        )

    count = int(matches[-1])

    if count != EXPECTED_PROFILE_CHECKS:

        raise RuntimeError(
            f"Expected {EXPECTED_PROFILE_CHECKS} "
            f"profile checks, received {count}."
        )

    return count


# ==========================================
# COMMERCE REGRESSION
# ==========================================


def run_commerce_regression(
    isolated_project,
    isolated_database
):

    print("\n" + "=" * 70)

    print("PHASE 2 — COMPLETE COMMERCE REGRESSION")

    print("=" * 70)

    child_code = f"""
import unittest

from pathlib import Path

import app.database as database

expected_database = Path(
    {str(isolated_database)!r}
).resolve()

if Path(database.DB_PATH).resolve() != expected_database:

    raise RuntimeError(
        "Unsafe database path detected."
    )

program = unittest.main(
    module=None,
    argv=[
        "unittest",
        "-v",
        *{list(COMMERCE_TEST_MODULES)!r}
    ],
    exit=False
)

result = program.result

if (
    not result.wasSuccessful()
    or result.testsRun != {EXPECTED_COMMERCE_TESTS}
    or result.skipped
    or result.expectedFailures
    or result.unexpectedSuccesses
):

    raise SystemExit(1)

if Path(database.DB_PATH).resolve() != expected_database:

    raise RuntimeError(
        "Database path was not restored."
    )

print(
    "ALL {EXPECTED_COMMERCE_TESTS} COMMERCE TESTS PASSED"
)
"""

    output = run_python(
        ["-c", child_code],
        isolated_project
    )

    if (
        f"ALL {EXPECTED_COMMERCE_TESTS} "
        "COMMERCE TESTS PASSED"
    ) not in output:

        raise RuntimeError(
            "Commerce regression did not pass."
        )

    return EXPECTED_COMMERCE_TESTS


# ==========================================
# MCP REGRESSION
# ==========================================


def run_mcp_regression(
    isolated_project,
    isolated_database
):

    print("\n" + "=" * 70)

    print("PHASE 3 — COMPLETE MCP REGRESSION")

    print("=" * 70)

    child_code = f"""
import unittest

from pathlib import Path

import app.database as database

expected_database = Path(
    {str(isolated_database)!r}
).resolve()

if Path(database.DB_PATH).resolve() != expected_database:

    raise RuntimeError(
        "Unsafe database path detected."
    )

program = unittest.main(
    module=None,
    argv=[
        "unittest",
        "-v",
        *{list(MCP_TEST_MODULES)!r}
    ],
    exit=False
)

result = program.result

if (
    not result.wasSuccessful()
    or result.testsRun != {EXPECTED_MCP_TESTS}
    or result.skipped
    or result.expectedFailures
    or result.unexpectedSuccesses
):

    raise SystemExit(1)

if Path(database.DB_PATH).resolve() != expected_database:

    raise RuntimeError(
        "Database path was not restored."
    )

print(
    "ALL {EXPECTED_MCP_TESTS} MCP TESTS PASSED"
)
"""

    output = run_python(
        ["-c", child_code],
        isolated_project
    )

    if (
        f"ALL {EXPECTED_MCP_TESTS} "
        "MCP TESTS PASSED"
    ) not in output:

        raise RuntimeError(
            "MCP regression did not pass."
        )

    return EXPECTED_MCP_TESTS


# ==========================================
# COMPLETE BACKEND REGRESSION
# ==========================================


def run_backend_regression():

    original_database = Path(
        database.DB_PATH
    ).resolve()

    if not original_database.is_file():

        raise RuntimeError(
            "Original database was not found."
        )

    for module in STANDALONE_TEST_MODULES:

        if not (
            PROJECT_ROOT / (module + ".py")
        ).is_file():

            raise RuntimeError(
                f"Missing required test module: {module}"
            )

    original_hashes = capture_database_hashes(
        original_database
    )

    print("=" * 70)

    print("TWIGGY GENIE")

    print("COMPLETE BACKEND REGRESSION")

    print("=" * 70)

    try:

        with TemporaryDirectory(
            prefix="twiggy_backend_regression_"
        ) as directory:

            isolated_project = (
                Path(directory)
                / "isolated_project"
            )

            isolated_database = (
                create_isolated_project(
                    original_database,
                    isolated_project
                )
            )

            print("\nBASELINE DATABASE VERIFICATION")

            verify_database(
                isolated_database
            )

            baseline_hashes = (
                capture_database_hashes(
                    isolated_database
                )
            )

            profile_checks = (
                run_profile_regression(
                    isolated_project
                )
            )

            commerce_tests = (
                run_commerce_regression(
                    isolated_project,
                    isolated_database
                )
            )

            mcp_tests = run_mcp_regression(
                isolated_project,
                isolated_database
            )

            print("\nFINAL DATABASE VERIFICATION")

            verify_database(
                isolated_database
            )

            if (
                capture_database_hashes(
                    isolated_database
                )
                != baseline_hashes
            ):

                raise RuntimeError(
                    "Isolated baseline database changed."
                )

            print(
                "PASS: Isolated baseline database unchanged"
            )

    finally:

        if (
            capture_database_hashes(
                original_database
            )
            != original_hashes
        ):

            raise RuntimeError(
                "Original database changed. "
                "Backend verification failed."
            )

        print(
            "PASS: Original database contents unchanged"
        )

    print("PASS: Temporary project removed")

    print("\n" + "=" * 70)

    print("FINAL BACKEND REGRESSION SUMMARY")

    print("=" * 70)

    print(
        "Profile suites passed:",
        EXPECTED_PROFILE_SUITES
    )

    print(
        "Profile checks passed:",
        profile_checks
    )

    print(
        "Commerce test modules passed:",
        len(COMMERCE_TEST_MODULES)
    )

    print(
        "Commerce test cases passed:",
        commerce_tests
    )

    print(
        "MCP test modules passed:",
        len(MCP_TEST_MODULES)
    )

    print(
        "MCP test cases passed:",
        mcp_tests
    )

    print(
        "Total reported passing checks and cases:",
        profile_checks + commerce_tests + mcp_tests
    )

    print("\nALL BACKEND REGRESSION TESTS PASSED")

    print("FINAL BACKEND VERIFICATION PASSED")

    print("=" * 70)


if __name__ == "__main__":

    run_backend_regression()
