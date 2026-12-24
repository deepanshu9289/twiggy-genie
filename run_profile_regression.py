
import os
import re
import sys
import sqlite3
import hashlib
import shutil
import subprocess
import time
import codecs

from pathlib import Path
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    print("TWIGGY GENIE - starting regression runner...", flush=True)

import app.database as database


PROJECT_ROOT = Path(__file__).resolve().parent


REQUIRED_TESTS = {
    "test_add_address.py",
    "test_complete_address.py",
    "test_profile_service_foundation.py",
    "test_profile_initialization.py",
    "test_update_customer_profile.py",
    "test_profile_concurrency.py",
    "test_address_concurrency.py",
    "test_profile_lifecycle.py",
}


EXPECTED_TEST_COUNTS = {
    "test_profile_service_foundation.py": 97,
    "test_profile_initialization.py": 54,
    "test_profile_concurrency.py": 26,
    "test_address_concurrency.py": 29,
    "test_profile_lifecycle.py": 50,
}


RELATED_MODULES = (
    "app.profile_service",
    "app.profile_validation",
    "app.address_service",
    "app.address_validation",
    "app.transaction_manager",
)


SUCCESS_PATTERN = re.compile(
    r"ALL\s+(\d+)\s+.*?TESTS?\s+PASSED",
    re.IGNORECASE
)


CHILD_RUNNER = """
import sys
import runpy

from pathlib import Path

import app.database as database

test_file = Path(sys.argv[1]).resolve()
temporary_database = Path(sys.argv[2]).resolve()

database.DB_PATH = temporary_database

sys.argv = [str(test_file)]

try:
    runpy.run_path(
        str(test_file),
        run_name="__main__"
    )

except SystemExit as error:

    if error.code not in (None, 0):
        raise

if Path(database.DB_PATH).resolve() != temporary_database:

    raise RuntimeError(
        "Test did not restore its database path."
    )
"""


def calculate_file_hash(path):

    path = Path(path)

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


def capture_database_hashes(database_path):

    return {

        "database": calculate_file_hash(
            database_path
        ),

        "wal": calculate_file_hash(
            Path(str(database_path) + "-wal")
        ),

        "journal": calculate_file_hash(
            Path(str(database_path) + "-journal")
        ),

    }


def discover_test_files():

    discovered = []

    for path in sorted(
        PROJECT_ROOT.glob("test_*.py")
    ):

        filename = path.name.lower()

        source = path.read_text(
            encoding="utf-8",
            errors="replace"
        )

        filename_matches = any(
            keyword in filename
            for keyword in (
                "profile",
                "address",
                "transaction",
            )
        )

        module_matches = any(
            module in source
            for module in RELATED_MODULES
        )

        if filename_matches or module_matches:

            discovered.append(path)

    discovered_names = {
        path.name
        for path in discovered
    }

    missing_tests = sorted(
        REQUIRED_TESTS - discovered_names
    )

    if missing_tests:

        raise RuntimeError(
            "Required regression tests are missing:\n"
            + "\n".join(missing_tests)
        )

    return discovered


def create_database_snapshot(
    original_path,
    snapshot_path
):

    source = sqlite3.connect(
        original_path.as_uri() + "?mode=ro",
        uri=True
    )

    destination = None

    try:

        destination = sqlite3.connect(
            snapshot_path
        )

        source.backup(destination)

        destination.commit()

    finally:

        if destination is not None:

            destination.close()

        source.close()


def verify_database_integrity(database_path):

    conn = sqlite3.connect(
        Path(database_path).resolve().as_uri()
        + "?mode=ro",
        uri=True
    )

    try:

        conn.execute(
            "PRAGMA foreign_keys = ON"
        )

        foreign_keys = conn.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0]

        if foreign_keys != 1:

            raise RuntimeError(
                "Foreign key enforcement failed."
            )

        integrity_results = conn.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        if integrity_results != [("ok",)]:

            raise RuntimeError(
                f"Database integrity failure: "
                f"{integrity_results}"
            )

        foreign_key_errors = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if foreign_key_errors:

            raise RuntimeError(
                f"Foreign key violations: "
                f"{foreign_key_errors}"
            )

        existing_tables = {

            row[0]

            for row in conn.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            ).fetchall()

        }

        required_tables = {
            "users",
            "customer_profiles",
            "customer_addresses",
        }

        missing_tables = (
            required_tables - existing_tables
        )

        if missing_tables:

            raise RuntimeError(
                f"Required database tables missing: "
                f"{sorted(missing_tables)}"
            )

        duplicate_profiles = conn.execute(
            """
            SELECT user_id, COUNT(*)
            FROM customer_profiles
            GROUP BY user_id
            HAVING COUNT(*) > 1
            """
        ).fetchall()

        if duplicate_profiles:

            raise RuntimeError(
                "Duplicate customer profiles detected."
            )

        duplicate_defaults = conn.execute(
            """
            SELECT user_id, COUNT(*)
            FROM customer_addresses
            WHERE is_default = 1
            GROUP BY user_id
            HAVING COUNT(*) > 1
            """
        ).fetchall()

        if duplicate_defaults:

            raise RuntimeError(
                "Multiple default addresses detected."
            )

        return True

    finally:

        conn.close()


def run_streaming_process(
    command,
    cwd,
    environment,
    log_path,
    timeout
):

    """
    Display test output as it arrives while
    retaining the complete test summary.
    """

    output = []

    decoder = codecs.getincrementaldecoder(
        "utf-8"
    )(errors="replace")

    start = time.monotonic()

    last_update = start

    with open(log_path, "wb") as writer, open(
        log_path, "rb"
    ) as reader:

        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=environment,
            stdout=writer,
            stderr=subprocess.STDOUT
        )

        try:

            while True:

                chunk = reader.read()

                if chunk:

                    rendered = decoder.decode(chunk)

                    output.append(rendered)

                    print(
                        rendered,
                        end="",
                        flush=True
                    )

                    last_update = time.monotonic()

                if process.poll() is not None:

                    tail = decoder.decode(
                        reader.read(),
                        final=True
                    )

                    if tail:

                        output.append(tail)

                        print(
                            tail,
                            end="",
                            flush=True
                        )

                    break

                now = time.monotonic()

                if now - start > timeout:

                    raise TimeoutError(
                        f"Test exceeded {timeout} seconds."
                    )

                if now - last_update >= 15:

                    print(
                        f"Still running "
                        f"({int(now - start)} seconds)...",
                        flush=True
                    )

                    last_update = now

                time.sleep(0.15)

        finally:

            if process.poll() is None:

                process.kill()

                process.wait()

    return subprocess.CompletedProcess(
        command,
        process.returncode,
        "".join(output),
        ""
    )


def run_test_file(test_file, database_path):

    original_database = Path(
        database.DB_PATH
    ).resolve()

    try:

        relative_database_path = (
            original_database.relative_to(
                PROJECT_ROOT
            )
        )

    except ValueError as error:

        raise RuntimeError(
            "Database is outside the project directory. "
            "Safe regression isolation cannot continue."
        ) from error

    suite_directory = Path(
        database_path
    ).resolve().parent

    isolated_project = (
        suite_directory
        / "isolated_project"
    )

    ignored_names = (
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    )

    print(
        "Preparing isolated project copy...",
        flush=True
    )

    database_artifacts = {

        original_database,

        Path(str(original_database) + "-wal"),

        Path(str(original_database) + "-shm"),

        Path(str(original_database) + "-journal"),

    }

    def ignore_project_items(directory, names):

        ignored = set()

        for name in names:

            item = Path(directory) / name

            is_junction = getattr(
                os.path,
                "isjunction",
                lambda _: False
            )

            if (
                name in ignored_names
                or item.resolve() in database_artifacts
                or item.is_symlink()
                or is_junction(item)
            ):

                ignored.add(name)

        return ignored

    shutil.copytree(
        PROJECT_ROOT,
        isolated_project,
        ignore=ignore_project_items
    )

    print(
        "Isolated project copy ready.",
        flush=True
    )

    isolated_project_database = (
        isolated_project
        / relative_database_path
    )

    isolated_project_database.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    for suffix in (
        "-wal",
        "-shm",
        "-journal",
    ):

        sidecar = Path(
            str(isolated_project_database)
            + suffix
        )

        if sidecar.exists():

            sidecar.unlink()

    shutil.copy2(
        database_path,
        isolated_project_database
    )

    isolated_test_file = (
        isolated_project
        / test_file.relative_to(PROJECT_ROOT)
    )

    environment = os.environ.copy()

    environment.pop(
        "PYTHONOPTIMIZE",
        None
    )

    environment["PYTHONUNBUFFERED"] = "1"

    environment["PYTHONIOENCODING"] = "utf-8"

    environment["PYTHONPATH"] = str(
        isolated_project
    )

    preflight_code = """
import sys
from pathlib import Path
import app.database as database

expected_database = Path(
    sys.argv[1]
).resolve()

actual_database = Path(
    database.DB_PATH
).resolve()

expected_project = Path(
    sys.argv[2]
).resolve()

module_path = Path(
    database.__file__
).resolve()

if expected_project not in module_path.parents:

    raise RuntimeError(
        "Database module is outside isolated project."
    )

if actual_database != expected_database:

    raise RuntimeError(
        f"Unsafe database path: {actual_database}"
    )

print("ISOLATED DATABASE PATH VERIFIED")
"""

    preflight = subprocess.run(
        [
            sys.executable,
            "-c",
            preflight_code,
            str(isolated_project_database),
            str(isolated_project),
        ],
        cwd=isolated_project,
        env=environment,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=30
    )

    if preflight.stdout:

        print(preflight.stdout)

    if preflight.stderr:

        print(preflight.stderr)

    if preflight.returncode != 0:

        raise RuntimeError(
            "Isolated project database verification "
            "failed. Test execution blocked."
        )

    print(
        f"Executing {test_file.name}...",
        flush=True
    )

    result = run_streaming_process(
        [
            sys.executable,
            "-u",
            "-c",
            CHILD_RUNNER,
            str(isolated_test_file),
            str(isolated_project_database),
        ],
        cwd=isolated_project,
        environment=environment,
        log_path=suite_directory / "suite_output.log",
        timeout=300
    )

    if result.returncode != 0:

        raise RuntimeError(
            f"{test_file.name} failed with "
            f"exit code {result.returncode}."
        )

    if test_file.name == "test_address_regression.py":

        if (
            "ALL ADDRESS REGRESSION SUITES PASSED"
            not in result.stdout
            or "ADDRESS MANAGEMENT VERIFIED"
            not in result.stdout
        ):

            raise RuntimeError(
                "Nested address regression did not "
                "complete successfully."
            )

        verify_database_integrity(
            isolated_project_database
        )

        print(
            "PASS: Nested address regression verified"
        )

        # Avoid counting child tests twice.

        return 0

    matches = SUCCESS_PATTERN.findall(
        result.stdout
    )

    if not matches:

        raise RuntimeError(
            f"{test_file.name} did not produce "
            "a recognized test success summary."
        )

    actual_count = int(matches[-1])

    expected_count = EXPECTED_TEST_COUNTS.get(
        test_file.name
    )

    if (
        expected_count is not None
        and actual_count != expected_count
    ):

        raise RuntimeError(
            f"Expected {expected_count} tests, "
            f"but received {actual_count}."
        )

    verify_database_integrity(
        isolated_project_database
    )

    return actual_count


def run_regression():

    """
    Run all discovered profile, address and
    transaction suites safely.
    """

    if not __debug__:

        raise RuntimeError(
            "Assertions must be enabled."
        )

    print("\nTWIGGY GENIE", flush=True)

    print(
        "COMPLETE PROFILE REGRESSION",
        flush=True
    )

    print("=" * 70, flush=True)

    original_database = Path(
        database.DB_PATH
    ).resolve()

    if not original_database.is_file():

        raise FileNotFoundError(
            f"Database not found: {original_database}"
        )

    try:

        original_database.relative_to(PROJECT_ROOT)

    except ValueError as error:

        raise RuntimeError(
            "Database must be inside the project directory."
        ) from error

    original_hashes = capture_database_hashes(
        original_database
    )

    test_files = discover_test_files()

    print(
        f"Discovered {len(test_files)} test suites:",
        flush=True
    )

    for test_file in test_files:

        print(
            f"  - {test_file.name}",
            flush=True
        )

    successful_suites = []

    failed_suites = []

    total_passed_tests = 0

    def check_original_database():

        current = capture_database_hashes(
            original_database
        )

        if current != original_hashes:

            changed = [

                key

                for key in original_hashes

                if original_hashes[key] != current[key]

            ]

            raise RuntimeError(
                "Original database changed. "
                "Regression stopped immediately. "
                f"Changed files: {', '.join(changed)}"
            )

        if Path(database.DB_PATH).resolve() != (
            original_database
        ):

            raise RuntimeError(
                "Original database path changed."
            )

    try:

        with TemporaryDirectory(
            prefix="twiggy_regression_"
        ) as temporary_directory:

            temporary_directory = Path(
                temporary_directory
            )

            snapshot = (
                temporary_directory
                / "baseline.db"
            )

            print(
                "\nCreating read-only database backup...",
                flush=True
            )

            create_database_snapshot(
                original_database,
                snapshot
            )

            verify_database_integrity(snapshot)

            check_original_database()

            print(
                "Baseline database verified.",
                flush=True
            )

            for index, test_file in enumerate(
                test_files,
                start=1
            ):

                print(
                    "\n" + "=" * 70,
                    flush=True
                )

                print(
                    f"RUNNING SUITE "
                    f"{index}/{len(test_files)}: "
                    f"{test_file.name}",
                    flush=True
                )

                test_directory = (
                    temporary_directory
                    / f"suite_{index}"
                )

                test_directory.mkdir()

                isolated_database = (
                    test_directory
                    / "test_database.db"
                )

                shutil.copy2(
                    snapshot,
                    isolated_database
                )

                try:

                    passed = run_test_file(
                        test_file,
                        isolated_database
                    )

                    successful_suites.append(
                        (
                            test_file.name,
                            passed
                        )
                    )

                    total_passed_tests += passed

                    print(
                        f"SUITE PASSED: {test_file.name}",
                        flush=True
                    )

                except Exception as error:

                    failed_suites.append(
                        (
                            test_file.name,
                            str(error)
                        )
                    )

                    print(
                        f"SUITE FAILED: {test_file.name}",
                        flush=True
                    )

                    print(
                        f"REASON: {error}",
                        flush=True
                    )

                check_original_database()

                # Conserve disk space after each suite.

                shutil.rmtree(test_directory)

    finally:

        check_original_database()

    print("\n" + "=" * 70, flush=True)

    print(
        "FINAL PROFILE VERIFICATION",
        flush=True
    )

    print("=" * 70, flush=True)

    verify_database_integrity(
        original_database
    )

    check_original_database()

    if temporary_directory.exists():

        raise RuntimeError(
            "Temporary regression directory remains."
        )

    for message in (

        "SQLite database integrity",

        "Foreign key integrity",

        "Required database tables",

        "No duplicate customer profiles",

        "No duplicate default addresses",

        "Original database path preserved",

        "Original database contents unchanged",

        "Temporary databases removed",

    ):

        print(
            f"PASS: {message}",
            flush=True
        )

    print("\n" + "=" * 70, flush=True)

    print(
        "REGRESSION SUMMARY",
        flush=True
    )

    print("=" * 70, flush=True)

    print(
        f"Total suites: {len(test_files)}",
        flush=True
    )

    print(
        f"Passed suites: {len(successful_suites)}",
        flush=True
    )

    print(
        f"Failed suites: {len(failed_suites)}",
        flush=True
    )

    print(
        f"Total individual tests reported passed: "
        f"{total_passed_tests}",
        flush=True
    )

    for filename, count in successful_suites:

        summary = (
            f"{count} tests"
            if count
            else "nested regression; not double-counted"
        )

        print(
            f"PASSED: {filename} ({summary})",
            flush=True
        )

    if failed_suites:

        print(
            "\nFAILED TEST SUITES",
            flush=True
        )

        for filename, error in failed_suites:

            print(
                f"{filename}: {error}",
                flush=True
            )

        raise SystemExit(1)

    print(
        "\nALL PROFILE REGRESSION SUITES PASSED",
        flush=True
    )

    print(
        "FINAL PROFILE VERIFICATION PASSED",
        flush=True
    )

    print("=" * 70, flush=True)


if __name__ == "__main__":

    run_regression()
