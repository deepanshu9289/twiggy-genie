import sys
import time
import subprocess

from pathlib import Path

from app.database import get_connection


# Project root directory

BASE_DIR = Path(__file__).resolve().parent


# Address regression test suites

TEST_SUITES = [

    ("test_complete_address.py", 32),

    ("test_address_service_foundation.py", 22),

    ("test_add_address.py", 29),

    ("test_get_addresses.py", 29),

    ("test_get_address_by_id.py", 35),

    ("test_update_address.py", 45),

    ("test_delete_address.py", 42),

    ("test_address_security.py", 45),

    ("test_address_lifecycle.py", 45)

]


# Verify that all testing files exist

def verify_test_files():

    missing_files = []

    for filename, expected_tests in TEST_SUITES:

        file_path = BASE_DIR / filename

        if not file_path.is_file():

            missing_files.append(filename)


    if missing_files:

        raise FileNotFoundError(
            "Missing test files: "
            + ", ".join(missing_files)
        )


    print("All address test files found.")


# Verify main database health

def verify_database():

    conn = get_connection()

    try:

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]


        foreign_key_errors = len(
            conn.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()
        )


        restaurants = conn.execute(
            "SELECT COUNT(*) FROM restaurants"
        ).fetchone()[0]


        dishes = conn.execute(
            "SELECT COUNT(*) FROM dishes"
        ).fetchone()[0]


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


        temporary_triggers = conn.execute(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = ?
            AND name GLOB ?
            """,
            (
                "trigger",
                "test_delete_*"
            )
        ).fetchone()[0]


        foreign_keys_enabled = conn.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0]


        # Validate database results

        assert integrity == "ok"

        assert foreign_key_errors == 0

        assert restaurants == 120

        assert dishes == 3000

        assert temporary_customers == 0

        assert temporary_triggers == 0

        assert foreign_keys_enabled == 1


        # Display database verification results

        print("Database integrity:", integrity)

        print("Foreign key errors:", foreign_key_errors)

        print("Restaurants:", restaurants)

        print("Dishes:", dishes)

        print("Temporary customers:", temporary_customers)

        print("Temporary triggers:", temporary_triggers)

        print("Foreign keys enabled:", foreign_keys_enabled)


    finally:

        conn.close()


# Execute an individual test suite

def run_test_suite(filename):

    file_path = BASE_DIR / filename

    start_time = time.perf_counter()


    result = subprocess.run(

        [
            sys.executable,
            str(file_path)
        ],

        cwd=str(BASE_DIR),

        check=False

    )


    elapsed_time = (
        time.perf_counter() - start_time
    )


    return {

        "filename": filename,

        "passed": result.returncode == 0,

        "returncode": result.returncode,

        "duration": round(elapsed_time, 2)

    }


# Execute complete address regression testing

def run_regression_tests():

    print("=" * 65)

    print("TWIGGY GENIE ADDRESS REGRESSION TESTING")

    print("=" * 65)


    # Start execution timer

    start_time = time.perf_counter()


    # Verify required test files

    print("\nVERIFYING TEST FILES\n")

    verify_test_files()


    # Verify database before testing

    print("\nPRE-TEST DATABASE VERIFICATION\n")

    verify_database()


    # Prepare testing results

    results = []

    passed_suites = 0

    failed_suites = 0

    expected_groups_in_passed_suites = 0


    # Execute all address test suites

    for index, suite in enumerate(
        TEST_SUITES,
        start=1
    ):

        filename, expected_tests = suite


        print("\n" + "-" * 65)

        print(
            f"RUNNING SUITE {index}/{len(TEST_SUITES)}"
        )

        print("File:", filename)

        print("Expected test groups:", expected_tests)

        print("-" * 65, flush=True)


        result = run_test_suite(filename)


        result["expected_tests"] = expected_tests

        results.append(result)


        if result["passed"]:

            passed_suites += 1

            expected_groups_in_passed_suites += (
                expected_tests
            )

            print("\nSUITE PASSED:", filename)


        else:

            failed_suites += 1

            print("\nSUITE FAILED:", filename)

            print(
                "Exit code:",
                result["returncode"]
            )


            # Stop testing after the first failure

            break


    # Verify database after testing

    print("\nPOST-TEST DATABASE VERIFICATION\n")

    verify_database()


    # Calculate total execution time

    total_duration = round(

        time.perf_counter() - start_time,

        2

    )


    # Display final regression report

    print("\n" + "=" * 65)

    print("FINAL ADDRESS REGRESSION REPORT")

    print("=" * 65)


    for result in results:

        status = (
            "PASSED"
            if result["passed"]
            else "FAILED"
        )


        print(

            f"{result['filename']}: "

            f"{status} "

            f"({result['duration']} seconds)"

        )


    print("\nTotal test suites:", len(TEST_SUITES))

    print("Executed suites:", len(results))

    print("Passed suites:", passed_suites)

    print("Failed suites:", failed_suites)

    print(
        "Expected groups in passed suites:",
        expected_groups_in_passed_suites
    )

    print("Total execution time:", total_duration, "seconds")


    # Determine final testing status

    if (

        failed_suites == 0

        and passed_suites == len(TEST_SUITES)

    ):

        print("\nALL ADDRESS REGRESSION SUITES PASSED")

        print("ADDRESS MANAGEMENT VERIFIED")

        print("=" * 65)

        return True


    print("\nADDRESS REGRESSION TESTING FAILED")

    print("=" * 65)

    return False


# Execute regression testing directly

if __name__ == "__main__":

    success = run_regression_tests()

    sys.exit(0 if success else 1)