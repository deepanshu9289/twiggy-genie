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

EXPECTED_MCP_TESTS = 106
EXPECTED_AI_TESTS = 405
EXPECTED_FOUNDATION_CHECKS = 26
EXPECTED_FOUNDATION_SMOKES = 1
EXPECTED_TOTAL_SUITES = 85
EXPECTED_ACCOUNT_TESTS = 24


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


AI_TEST_MODULES = (
    'test_ai_config',
    'test_conversation_service',
    'test_agent_mcp_client',
    'test_gemini_provider',
    'test_agent_reasoning',
    'test_agent_conversation_service',
    'test_agent_customer_context',
    'test_agent_action_policy',
    'test_agent_approval_service',
    'test_cart_revision_guard',
    'test_agent_approved_execution',
    'test_agent_cart_planning',
    'test_agent_order_execution',
    'test_agent_order_planning',
    'test_agent_order_cancellation',
    'test_agent_guardrails',
    'test_agent_http_api',
    'test_gemini_streaming',
    'test_agent_streaming',
    'test_agent_streaming_security',
)

FOUNDATION_TEST_SCRIPTS = (
    ('test_database', 'DATABASE CONNECTION SUCCESSFUL', 0),
    ('test_delivery', 'ALL 4 DELIVERY TESTS PASSED', 4),
    ('test_security', 'ALL 7 SECURITY TESTS PASSED', 7),
    ('test_user_service', 'ALL 7 USER SERVICE TESTS PASSED', 7),
    ('test_auth_api', 'ALL 8 AUTHENTICATION SECURITY TESTS PASSED', 8),
)

PROFILE_TEST_MODULES = (
    'test_add_address',
    'test_address_concurrency',
    'test_address_lifecycle',
    'test_address_regression',
    'test_address_security',
    'test_address_service_foundation',
    'test_automatic_default_address',
    'test_combined_profile_validation',
    'test_complete_address',
    'test_customer_context',
    'test_customer_journey',
    'test_default_address_concurrency',
    'test_default_address_regression',
    'test_default_address_repair',
    'test_default_address_replacement',
    'test_default_address_security',
    'test_delete_address',
    'test_food_safety',
    'test_get_address_by_id',
    'test_get_addresses',
    'test_get_customer_profile',
    'test_get_default_address',
    'test_jain_preferences',
    'test_min_rating',
    'test_partial_customer_profile',
    'test_personalized_delivery',
    'test_personalized_recommendations',
    'test_preferred_budget',
    'test_preferred_city',
    'test_preferred_platform',
    'test_profile_concurrency',
    'test_profile_database',
    'test_profile_initialization',
    'test_profile_input_security',
    'test_profile_lifecycle',
    'test_profile_service_foundation',
    'test_profile_transaction_safety',
    'test_profile_validation',
    'test_protected_profile_api',
    'test_reset_customer_profile',
    'test_set_default_address',
    'test_spice_preferences',
    'test_transaction_safety',
    'test_update_address',
    'test_update_customer_profile',
)

# Account tests use their own synthetic database and mocked email transport.
# Keep exact counts for every module so missing tests cannot silently pass.
ACCOUNT_TEST_MODULES = (
    ("test_email_registration", 12),
    ("test_account_deletion", 12)
)


STANDALONE_TEST_MODULES = (
    COMMERCE_TEST_MODULES + MCP_TEST_MODULES + AI_TEST_MODULES
    + tuple(module for module, _ in ACCOUNT_TEST_MODULES)
    + tuple(module for module, _, _ in FOUNDATION_TEST_SCRIPTS)
)

ALL_TEST_MODULES = PROFILE_TEST_MODULES + STANDALONE_TEST_MODULES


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
    "evaluation_customers",
    "agent_conversations",
    "agent_turns",
    "agent_tool_events",
    "agent_action_approvals",
    "agent_action_dispatches"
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
        ),
        "shm": calculate_file_hash(
            Path(str(path) + "-shm")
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

        # Verify the exact concurrency indexes in the uploaded AI schema.
        required_agent_indexes = {
            "idx_agent_conversations_user",
            "idx_agent_turns_conversation",
            "idx_agent_turns_user",
            "idx_agent_one_running_turn",
            "idx_agent_running_turn_leases",
            "idx_agent_tool_events_turn",
            "idx_agent_single_pending_approval",
            "idx_agent_approval_customer_state",
            "idx_agent_approval_expiration"
        }
        indexes = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index'"
        )}
        missing_indexes = required_agent_indexes - indexes
        if missing_indexes:
            raise RuntimeError("Missing AI indexes: " + ", ".join(sorted(missing_indexes)))

        for table, index, condition in (
            ("agent_turns", "idx_agent_one_running_turn", "wherestatus='running'"),
            ("agent_action_approvals", "idx_agent_single_pending_approval", "wherestate='pending'")
        ):
            entries = {row[1]: row for row in conn.execute(f"PRAGMA index_list('{table}')")}
            row = entries.get(index)
            columns = [column[2] for column in conn.execute(f"PRAGMA index_info('{index}')")]
            definition = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='index' AND name=?", (index,)
            ).fetchone()
            normalized = re.sub(r"\s+", "", (definition[0] or "").lower()) if definition else ""
            if not row or row[2] != 1 or row[4] != 1 or columns != ["conversation_id"] or condition not in normalized:
                raise RuntimeError("Invalid AI concurrency index: " + index)
        print("PASS: AI conversation and approval indexes")

        # Do not assume an unresolved mutation failed. Existing RUNNING or
        # UNKNOWN records are permitted, but cross-owner references are not.
        if conn.execute("""
            SELECT 1 FROM agent_turns
            GROUP BY conversation_id, client_request_id HAVING COUNT(*) > 1
        """).fetchone():
            raise RuntimeError("Duplicate AI client request ID")
        if conn.execute("""
            SELECT 1 FROM agent_turns WHERE status='RUNNING'
            GROUP BY conversation_id HAVING COUNT(*) > 1
        """).fetchone():
            raise RuntimeError("Multiple running turns in one conversation")
        if conn.execute("""
            SELECT 1 FROM agent_action_approvals WHERE state='PENDING'
            GROUP BY conversation_id HAVING COUNT(*) > 1
        """).fetchone():
            raise RuntimeError("Multiple pending actions in one conversation")
        if conn.execute("""
            SELECT 1 FROM agent_action_dispatches AS d
            LEFT JOIN agent_action_approvals AS a ON d.approval_id=a.id
            WHERE a.id IS NULL
        """).fetchone():
            raise RuntimeError("Orphaned AI action reservation")
        print("PASS: AI request, turn, approval and dispatch integrity")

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

expected_suite_names = {sorted(module + ".py" for module in PROFILE_TEST_MODULES)!r}
actual_suite_names = sorted(path.name for path in suites)
if len(suites) != {EXPECTED_PROFILE_SUITES} or actual_suite_names != expected_suite_names:
    raise RuntimeError(
        "Profile regression discovery mismatch. Missing: "
        + str(sorted(set(expected_suite_names) - set(actual_suite_names)))
        + "; unexpected: "
        + str(sorted(set(actual_suite_names) - set(expected_suite_names)))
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


def run_ai_regression(
    isolated_project,
    isolated_database
):

    print("\n" + "=" * 70)

    print("PHASE 4 — COMPLETE AI AGENT REGRESSION")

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
        *{list(AI_TEST_MODULES)!r}
    ],
    exit=False
)

result = program.result

if (
    not result.wasSuccessful()
    or result.testsRun != {EXPECTED_AI_TESTS}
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
    "ALL {EXPECTED_AI_TESTS} AI AGENT TESTS PASSED"
)
"""

    output = run_python(
        ["-c", child_code],
        isolated_project
    )

    if (
        f"ALL {EXPECTED_AI_TESTS} "
        "AI AGENT TESTS PASSED"
    ) not in output:

        raise RuntimeError(
            "AI agent regression did not pass."
        )

    return EXPECTED_AI_TESTS



# ==========================================
# FOUNDATION SCRIPTS — SEPARATE DISPOSABLE DATABASES
# ==========================================

def run_foundation_regression(isolated_project, isolated_database):
    print("\n" + "=" * 70)
    print("PHASE 5 — FOUNDATION AND AUTHENTICATION REGRESSION")
    print("=" * 70)

    checks = 0
    smokes = 0
    for module, marker, expected_checks in FOUNDATION_TEST_SCRIPTS:
        print("\nRunning:", module + ".py")
        # These original scripts run assertions at module scope or under
        # __main__, rather than defining unittest.TestCase subclasses.
        # They may register/delete a customer. Never point them at the
        # original database OR the isolated baseline used by earlier suites.
        with TemporaryDirectory(prefix="twiggy_foundation_") as folder:
            child_database = Path(folder).resolve() / "foundation.db"
            create_database_snapshot(isolated_database, child_database)
            child_code = f"""
import runpy
from pathlib import Path
import app.database as database

baseline = Path({str(isolated_database)!r}).resolve()
temporary = Path({str(child_database)!r}).resolve()
if Path(database.DB_PATH).resolve() != baseline or temporary == baseline:
    raise RuntimeError("Unsafe database path detected.")
database.DB_PATH = temporary
conn = database.get_connection()
try:
    actual = Path(conn.execute("PRAGMA database_list").fetchone()[2]).resolve()
    if actual != temporary:
        raise RuntimeError("Foundation test connection escaped isolation.")
finally:
    conn.close()

runpy.run_path({str(isolated_project / (module + ".py"))!r}, run_name="__main__")
if Path(database.DB_PATH).resolve() != temporary:
    raise RuntimeError("Foundation test changed its isolated database path.")
print("FOUNDATION SCRIPT EXIT VERIFIED")
"""
            output = run_python(["-c", child_code], isolated_project)
            lines = output.splitlines()
            if lines.count(marker) != 1 or lines.count("FOUNDATION SCRIPT EXIT VERIFIED") != 1:
                raise RuntimeError(f"{module}: required success marker missing or duplicated.")
            if expected_checks:
                # Auth, security and service scripts print numbered PASS
                # messages. Delivery prints exactly four standalone PASSED.
                if module == "test_delivery":
                    observed = sum(line.strip() == "PASSED" for line in lines)
                else:
                    observed = sum(bool(re.fullmatch(r"Test \d+: .+ - PASSED", line.strip())) for line in lines)
                if observed != expected_checks:
                    raise RuntimeError(f"{module}: expected {expected_checks} checks, received {observed}.")
                checks += observed
            else:
                smokes += 1
            verify_database(child_database)
            print("PASS:", module, "disposable database verified")
    if checks != EXPECTED_FOUNDATION_CHECKS or smokes != EXPECTED_FOUNDATION_SMOKES:
        raise RuntimeError("Foundation regression count mismatch.")
    print(f"ALL {checks} FOUNDATION CHECKS AND {smokes} DATABASE SMOKE CHECK PASSED")
    return checks, smokes



def run_account_regression(isolated_project, isolated_database):
    print("\n" + "=" * 70)
    print("PHASE 6 — ACCOUNT REGISTRATION AND DELETION SECURITY")
    print("=" * 70)

    before = capture_database_hashes(isolated_database)
    total = 0
    for module, expected_count in ACCOUNT_TEST_MODULES:
        print("\nRunning:", module + ".py")
        # Separate processes prevent mocked SMTP, database patches and
        # temporary account fixtures from leaking into another test module.
        child_code = f"""
import unittest
from pathlib import Path
import app.database as database

expected_database = Path({str(isolated_database)!r}).resolve()
if Path(database.DB_PATH).resolve() != expected_database:
    raise RuntimeError("Unsafe database path detected.")

suite = unittest.defaultTestLoader.loadTestsFromName({module!r})
if suite.countTestCases() != {expected_count}:
    raise RuntimeError("Account security suite test count mismatch.")

result = unittest.TextTestRunner(verbosity=2).run(suite)
if (
    not result.wasSuccessful()
    or result.testsRun != {expected_count}
    or result.skipped
    or result.expectedFailures
    or result.unexpectedSuccesses
):
    raise SystemExit(1)

if Path(database.DB_PATH).resolve() != expected_database:
    raise RuntimeError("Account test did not restore the database path.")

print("ACCOUNT MODULE VERIFIED: {module} ({expected_count} tests)")
"""
        try:
            output = run_python(["-c", child_code], isolated_project)
        finally:
            if capture_database_hashes(isolated_database) != before:
                raise RuntimeError(
                    "Account tests changed the isolated baseline database."
                )
        marker = f"ACCOUNT MODULE VERIFIED: {module} ({expected_count} tests)"
        if output.splitlines().count(marker) != 1:
            raise RuntimeError(f"{module}: missing or duplicate success marker.")
        total += expected_count

    if total != EXPECTED_ACCOUNT_TESTS:
        raise RuntimeError("Account security regression count mismatch.")
    print(f"ALL {total} ACCOUNT SECURITY TESTS PASSED")
    return total


def verify_test_inventory():
    expected = {module + ".py" for module in ALL_TEST_MODULES}
    actual = {path.name for path in PROJECT_ROOT.glob("test_*.py") if path.is_file()}
    if len(ALL_TEST_MODULES) != EXPECTED_TOTAL_SUITES or len(expected) != EXPECTED_TOTAL_SUITES:
        raise RuntimeError("Regression registration contains missing or duplicate test modules.")
    if actual != expected:
        raise RuntimeError(
            "Test inventory changed. Missing: "
            + ", ".join(sorted(expected - actual))
            + "; unregistered: "
            + ", ".join(sorted(actual - expected))
        )
    print(f"PASS: All {len(expected)} test files registered exactly once")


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

    verify_test_inventory()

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

            ai_tests = run_ai_regression(
                isolated_project,
                isolated_database
            )
            foundation_checks, foundation_smokes = run_foundation_regression(
                isolated_project,
                isolated_database
            )

            account_tests = run_account_regression(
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

    print("AI agent test modules passed:", len(AI_TEST_MODULES))
    print("AI agent test cases passed:", ai_tests)
    print("Foundation scripts passed:", len(FOUNDATION_TEST_SCRIPTS))
    print("Foundation assertion checks passed:", foundation_checks)
    print("Foundation database smoke checks passed:", foundation_smokes)
    print("Account security modules passed:", len(ACCOUNT_TEST_MODULES))
    print("Account security test cases passed:", account_tests)
    print("Total test files passed:", EXPECTED_TOTAL_SUITES)
    total = (
        profile_checks + commerce_tests + mcp_tests + ai_tests
        + foundation_checks + account_tests
    )
    print("Total reported passing checks and cases:", total)
    print("Total including database smoke check:", total + foundation_smokes)
    print("Live external Gemini checks: separate opt-in verifiers (not counted)")

    print("\nALL BACKEND REGRESSION TESTS PASSED")

    print("FINAL BACKEND VERIFICATION PASSED")

    print("=" * 70)


if __name__ == "__main__":
    # Unicode test output must work on Windows CMD as well as UTF-8 shells.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    run_backend_regression()
