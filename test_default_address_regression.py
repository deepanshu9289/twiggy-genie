import hashlib
import os
import re
import sqlite3
import subprocess
import sys
import time

from pathlib import Path

import app.database as database


# Project configuration

BASE_DIR = Path(__file__).resolve().parent

TEST_TIMEOUT = 120


# Default address test suite configuration

TEST_SUITES = [

    ("test_automatic_default_address.py", 20),

    ("test_get_default_address.py", 25),

    ("test_set_default_address.py", 35),

    ("test_default_address_replacement.py", 40),

    ("test_default_address_repair.py", 30),

    ("test_transaction_safety.py", 30),

    ("test_default_address_security.py", 40),

    ("test_default_address_concurrency.py", 35)

]


# Calculate expected test group count

EXPECTED_TOTAL_GROUPS = sum(

    groups

    for _, groups in TEST_SUITES

)


# Calculate database fingerprint

def calculate_database_hash(file_path):

    file_path = Path(file_path)

    hasher = hashlib.sha256()

    with file_path.open("rb") as file:

        for chunk in iter(
            lambda: file.read(65536),
            b""
        ):

            hasher.update(chunk)

    return hasher.hexdigest()


# Capture database files and fingerprints

def capture_database_fingerprints():

    database_path = Path(database.DB_PATH)

    fingerprints = {}

    for suffix in [

        "",
        "-wal",
        "-shm",
        "-journal"

    ]:

        file_path = Path(
            str(database_path) + suffix
        )

        if file_path.exists():

            fingerprints[suffix] = (
                calculate_database_hash(file_path)
            )

        else:

            fingerprints[suffix] = None

    return fingerprints


# Verify required test files

def verify_test_files():

    print("\nVerifying required test files...\n")

    missing_files = []

    for filename, expected_groups in TEST_SUITES:

        file_path = BASE_DIR / filename

        if not file_path.is_file():

            missing_files.append(filename)

            print(f"MISSING: {filename}")

        else:

            print(
                f"FOUND: {filename} "
                f"({expected_groups} groups)"
            )

    if missing_files:

        raise RuntimeError(
            "Required test files are missing."
        )

    print("\nAll required test files verified.")


# Verify database safety and integrity

def verify_database_state():

    database_path = Path(
        database.DB_PATH
    ).resolve()

    if not database_path.is_file():

        raise RuntimeError(
            "Original database does not exist."
        )


    # Open original database in read-only mode

    database_uri = (
        database_path.as_uri() + "?mode=ro"
    )

    conn = sqlite3.connect(
        database_uri,
        uri=True
    )

    try:

        conn.execute(
            "PRAGMA foreign_keys = ON"
        )


        # Verify database integrity

        integrity_result = conn.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        if integrity_result != [("ok",)]:

            raise RuntimeError(
                "Database integrity check failed."
            )


        # Verify foreign key configuration

        foreign_keys_enabled = conn.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0]

        if foreign_keys_enabled != 1:

            raise RuntimeError(
                "Foreign key enforcement is disabled."
            )


        # Verify foreign key relationships

        foreign_key_errors = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if foreign_key_errors:

            raise RuntimeError(
                "Foreign key violations detected."
            )


        # Detect customers with multiple defaults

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


        # Detect active customers with missing defaults

        missing_defaults = conn.execute(
            """
            SELECT ca.user_id
            FROM customer_addresses ca
            INNER JOIN users u
                ON ca.user_id = u.id
            WHERE u.is_active = 1
            GROUP BY ca.user_id
            HAVING SUM(ca.is_default) = 0
            """
        ).fetchall()

        if missing_defaults:

            raise RuntimeError(
                "Active customers with missing "
                "default addresses detected."
            )


        # Capture database record counts

        table_counts = {}

        for table_name in [

            "users",
            "customer_profiles",
            "customer_addresses",
            "restaurants",
            "dishes"

        ]:

            count = conn.execute(
                f"SELECT COUNT(*) FROM {table_name}"
            ).fetchone()[0]

            table_counts[table_name] = count


        # Verify original seed dataset

        if table_counts["restaurants"] != 120:

            raise RuntimeError(
                "Unexpected restaurant count."
            )

        if table_counts["dishes"] != 3000:

            raise RuntimeError(
                "Unexpected dish count."
            )


        # Detect temporary test customers

        temporary_customers = conn.execute(
            """
            SELECT COUNT(*)
            FROM users
            WHERE full_name = ?
            """,
            (
                "Temporary Address Creation Customer",
            )
        ).fetchone()[0]

        if temporary_customers != 0:

            raise RuntimeError(
                "Temporary test customers detected "
                "in the original database."
            )


        # Detect leftover temporary deletion triggers

        temporary_triggers = conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'trigger'
            AND name GLOB 'test_delete_*'
            """
        ).fetchall()

        if temporary_triggers:

            raise RuntimeError(
                "Temporary testing triggers detected."
            )


        return {

            "integrity": "ok",

            "foreign_key_errors": 0,

            "duplicate_defaults": 0,

            "missing_defaults": 0,

            "temporary_customers": 0,

            "temporary_triggers": 0,

            "table_counts": table_counts

        }

    finally:

        conn.close()


# Display database verification results

def display_database_state(state):

    print(
        "Database integrity:",
        state["integrity"]
    )

    print(
        "Foreign key errors:",
        state["foreign_key_errors"]
    )

    print(
        "Duplicate defaults:",
        state["duplicate_defaults"]
    )

    print(
        "Missing defaults:",
        state["missing_defaults"]
    )

    print(
        "Temporary customers:",
        state["temporary_customers"]
    )

    print(
        "Temporary triggers:",
        state["temporary_triggers"]
    )

    for table_name, count in (
        state["table_counts"].items()
    ):

        print(
            f"{table_name}: {count}"
        )


# Execute an individual test suite

def execute_test_suite(
    filename,
    expected_groups
):

    print("\n" + "=" * 70)

    print(f"RUNNING: {filename}")

    print(
        f"Expected test groups: {expected_groups}"
    )

    print("=" * 70)

    start_time = time.perf_counter()

    file_path = BASE_DIR / filename


    # Ensure Python assertions remain enabled

    environment = os.environ.copy()

    environment.pop(
        "PYTHONOPTIMIZE",
        None
    )

    environment["PYTHONIOENCODING"] = "utf-8"


    try:

        process = subprocess.run(

            [
                sys.executable,
                "-u",
                str(file_path)
            ],

            cwd=str(BASE_DIR),

            capture_output=True,

            text=True,

            encoding="utf-8",

            errors="replace",

            timeout=TEST_TIMEOUT,

            env=environment

        )

    except subprocess.TimeoutExpired:

        elapsed = (
            time.perf_counter() - start_time
        )

        print(
            f"FAILED: {filename} exceeded "
            f"{TEST_TIMEOUT} seconds."
        )

        return {

            "filename": filename,

            "expected_groups": expected_groups,

            "reported_groups": 0,

            "status": "FAILED",

            "reason": "Execution timeout",

            "elapsed": elapsed

        }

    except OSError as error:

        elapsed = (
            time.perf_counter() - start_time
        )

        print(
            f"FAILED: Unable to execute {filename}"
        )

        return {

            "filename": filename,

            "expected_groups": expected_groups,

            "reported_groups": 0,

            "status": "FAILED",

            "reason": str(error),

            "elapsed": elapsed

        }


    elapsed = (
        time.perf_counter() - start_time
    )


    # Display test output

    if process.stdout:

        print(process.stdout.rstrip())

    if process.stderr:

        print("\nStandard error:")

        print(process.stderr.rstrip())


    # Extract reported test group count

    matches = re.findall(

        r"^\s*ALL\s+(\d+)\s+"
        r"[A-Z0-9 _-]+TESTS PASSED\s*$",

        process.stdout,

        flags=re.MULTILINE | re.IGNORECASE

    )

    reported_groups = (

        int(matches[-1])

        if matches

        else 0

    )


    # Verify successful execution

    if process.returncode != 0:

        status = "FAILED"

        reason = (
            f"Process exit code: "
            f"{process.returncode}"
        )

    elif reported_groups != expected_groups:

        status = "FAILED"

        reason = (
            f"Expected {expected_groups} groups, "
            f"reported {reported_groups}."
        )

    else:

        status = "PASSED"

        reason = "All expected groups reported passed"


    print("\n" + "-" * 70)

    print(f"Suite: {filename}")

    print(f"Status: {status}")

    print(f"Reason: {reason}")

    print(
        f"Execution time: {elapsed:.2f} seconds"
    )

    print("-" * 70)


    return {

        "filename": filename,

        "expected_groups": expected_groups,

        "reported_groups": reported_groups,

        "status": status,

        "reason": reason,

        "elapsed": elapsed

    }


# Display consolidated test report

def display_test_report(
    results,
    total_elapsed,
    database_safe
):

    passed_suites = [

        result

        for result in results

        if result["status"] == "PASSED"

    ]

    failed_suites = [

        result

        for result in results

        if result["status"] == "FAILED"

    ]

    passed_groups = sum(

        result["reported_groups"]

        for result in passed_suites

    )


    print("\n" + "=" * 70)

    print("DEFAULT ADDRESS REGRESSION REPORT")

    print("=" * 70)


    for result in results:

        print(

            f"{result['filename']}: "

            f"{result['status']} "

            f"({result['reported_groups']}/"

            f"{result['expected_groups']} groups, "

            f"{result['elapsed']:.2f} seconds)"

        )


    print("\nTotal test suites:", len(TEST_SUITES))

    print("Executed suites:", len(results))

    print("Passed suites:", len(passed_suites))

    print("Failed suites:", len(failed_suites))

    print(
        "Expected test groups:",
        EXPECTED_TOTAL_GROUPS
    )

    print(
        "Reported groups in passed suites:",
        passed_groups
    )

    print(
        "Total execution time:",
        f"{total_elapsed:.2f} seconds"
    )

    print(
        "Database safety:",
        "VERIFIED" if database_safe else "FAILED"
    )


    all_passed = (

        len(results) == len(TEST_SUITES)

        and len(passed_suites) == len(TEST_SUITES)

        and len(failed_suites) == 0

        and passed_groups == EXPECTED_TOTAL_GROUPS

        and database_safe

    )


    print("\n" + "=" * 70)

    if all_passed:

        print(
            "ALL DEFAULT ADDRESS REGRESSION "
            "SUITES PASSED"
        )

        print(
            f"ALL {passed_groups} DEFAULT ADDRESS "
            "TEST GROUPS REPORTED PASSED"
        )

        print(
            "DEFAULT ADDRESS MANAGEMENT VERIFIED"
        )

    else:

        print(
            "DEFAULT ADDRESS REGRESSION TESTING FAILED"
        )

    print("=" * 70)


    return all_passed


# Execute complete default address regression

def run_tests():

    start_time = time.perf_counter()

    results = []

    database_safe = False


    print("=" * 70)

    print("TWIGGY GENIE")

    print("DEFAULT ADDRESS REGRESSION TESTING")

    print("=" * 70)


    # Verify assertions are enabled

    if not __debug__:

        print(
            "ERROR: Python assertions are disabled."
        )

        return 1


    # Verify files and original database

    try:

        verify_test_files()

        print("\nPRE-TEST DATABASE VERIFICATION\n")

        original_state = verify_database_state()

        display_database_state(
            original_state
        )

        original_fingerprints = (
            capture_database_fingerprints()
        )

        print(
            "\nOriginal database fingerprints recorded."
        )

    except Exception as error:

        print(f"\nPRE-TEST CHECK FAILED: {error}")

        return 1


    # Execute every configured test suite

    try:

        for filename, expected_groups in TEST_SUITES:

            result = execute_test_suite(
                filename,
                expected_groups
            )

            results.append(result)

    finally:


        # Verify database even after a test failure

        print("\nPOST-TEST DATABASE VERIFICATION\n")

        try:

            final_state = verify_database_state()

            display_database_state(
                final_state
            )

            final_fingerprints = (
                capture_database_fingerprints()
            )

            if final_state != original_state:

                raise RuntimeError(
                    "Original database state changed."
                )

            if (
                final_fingerprints
                != original_fingerprints
            ):

                raise RuntimeError(
                    "Original database fingerprints "
                    "changed during testing."
                )

            database_safe = True

            print(
                "\nOriginal database remains unchanged."
            )

        except Exception as error:

            print(
                f"\nDATABASE SAFETY CHECK FAILED: "
                f"{error}"
            )


    total_elapsed = (
        time.perf_counter() - start_time
    )


    # Generate final report

    all_passed = display_test_report(

        results,

        total_elapsed,

        database_safe

    )


    # Return appropriate process exit code

    if all_passed:

        return 0

    return 1


# Execute automated runner directly

if __name__ == "__main__":

    sys.exit(
        run_tests()
    )