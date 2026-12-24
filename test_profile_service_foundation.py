import hashlib

import json

import sqlite3

from pathlib import Path

from tempfile import TemporaryDirectory

from uuid import uuid4

import app.database as database

from app.database import (
    get_connection,
    create_users_table,
    create_customer_profile_tables,
)

from app.profile_validation import (
    get_default_profile_preferences,
    PROFILE_EDITABLE_FIELDS,
)

from app.profile_service import (

    PROFILE_DATABASE_FIELDS,

    PROFILE_SELECT_COLUMNS,

    ProfileServiceError,

    InvalidProfileCustomerError,

    ProfileCustomerNotFoundError,

    InactiveProfileCustomerError,

    CustomerProfileNotFoundError,

    ProfileDatabaseError,

    ProfileDataIntegrityError,

    normalize_profile_user_id,

    ensure_active_profile_customer,

    get_customer_profile_row,

    deserialize_profile_list,

    serialize_customer_profile,

    extract_profile_preferences,

)


def calculate_database_hash(path):

    path = Path(path)

    return hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def expect_error(error_type, function, *args):

    try:

        function(*args)

    except error_type:

        return True


    raise AssertionError(
        f"Expected {error_type.__name__} "
        f"from {function.__name__}"
    )


def create_test_customer(conn, user_id, active=1):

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

            "Temporary Profile Service Customer",

            f"{user_id}@example.com",

            "temporary-test-placeholder",

            active,

        )

    )


def run_tests():

    if not __debug__:

        raise RuntimeError(
            "Tests must run with assertions enabled."
        )


    passed = 0


    def check(condition, description):

        nonlocal passed

        assert condition, description

        passed += 1

        print(
            f"PASS {passed}: {description}"
        )


    print("\nPROFILE SERVICE FOUNDATION TESTS")

    print("=" * 65)


    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )


    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (

            Path(temporary_directory)

            / "profile_foundation_test.db"

        )


        try:

            database.DB_PATH = temporary_db_path


            create_users_table()

            create_customer_profile_tables()


            conn = get_connection()


            try:

                customer_one = str(uuid4())

                customer_two = str(uuid4())

                inactive_customer = str(uuid4())

                unknown_customer = str(uuid4())


                create_test_customer(
                    conn,
                    customer_one
                )


                create_test_customer(
                    conn,
                    customer_two
                )


                create_test_customer(
                    conn,
                    inactive_customer,
                    active=0
                )


                conn.execute(

                    """
                    INSERT INTO customer_profiles (
                        user_id
                    )

                    VALUES (?)
                    """,

                    (customer_one,)

                )


                conn.commit()


                # SECTION 1: Configuration

                check(
                    len(PROFILE_DATABASE_FIELDS) == 12,
                    "Twelve database fields configured"
                )


                check(
                    len(PROFILE_EDITABLE_FIELDS) == 9,
                    "Nine editable fields configured"
                )


                check(
                    PROFILE_SELECT_COLUMNS
                    == ", ".join(PROFILE_DATABASE_FIELDS),
                    "SQL column configuration verified"
                )


                exception_classes = [

                    InvalidProfileCustomerError,

                    ProfileCustomerNotFoundError,

                    InactiveProfileCustomerError,

                    CustomerProfileNotFoundError,

                    ProfileDatabaseError,

                    ProfileDataIntegrityError,

                ]


                check(
                    all(
                        issubclass(
                            error_class,
                            ProfileServiceError
                        )
                        for error_class in exception_classes
                    ),
                    "Custom exception hierarchy verified"
                )


                # SECTION 2: UUID validation

                check(
                    normalize_profile_user_id(
                        customer_one
                    ) == customer_one,
                    "Canonical UUID accepted"
                )


                check(
                    normalize_profile_user_id(
                        customer_one.upper()
                    ) == customer_one,
                    "Uppercase UUID normalized"
                )


                check(
                    normalize_profile_user_id(
                        f"  {customer_one}  "
                    ) == customer_one,
                    "UUID whitespace normalized"
                )


                invalid_ids = [

                    None,

                    123,

                    True,

                    [],

                    {},

                    "",

                    "   ",

                    "invalid-uuid",

                    customer_one.replace("-", ""),

                    "{" + customer_one + "}",

                    customer_one + "\n",

                    "' OR 1=1 --",

                ]


                for value in invalid_ids:

                    check(
                        expect_error(
                            InvalidProfileCustomerError,
                            normalize_profile_user_id,
                            value
                        ),
                        f"Invalid UUID rejected: {value!r}"
                    )


                # SECTION 3: Customer verification

                check(
                    ensure_active_profile_customer(
                        conn,
                        customer_one
                    ) == customer_one,
                    "First active customer verified"
                )


                check(
                    ensure_active_profile_customer(
                        conn,
                        customer_two
                    ) == customer_two,
                    "Second active customer verified"
                )


                check(
                    expect_error(
                        ProfileCustomerNotFoundError,
                        ensure_active_profile_customer,
                        conn,
                        unknown_customer
                    ),
                    "Unknown customer rejected"
                )


                check(
                    expect_error(
                        InactiveProfileCustomerError,
                        ensure_active_profile_customer,
                        conn,
                        inactive_customer
                    ),
                    "Inactive customer rejected"
                )


                # SECTION 4: Profile retrieval

                row = get_customer_profile_row(
                    conn,
                    customer_one
                )


                check(
                    row is not None,
                    "Existing profile retrieved"
                )


                check(
                    row["user_id"] == customer_one,
                    "Correct customer profile retrieved"
                )


                check(
                    get_customer_profile_row(
                        conn,
                        customer_two
                    ) is None,
                    "Missing profile returns None"
                )


                check(
                    expect_error(
                        ProfileCustomerNotFoundError,
                        get_customer_profile_row,
                        conn,
                        unknown_customer
                    ),
                    "Unknown customer profile rejected"
                )


                check(
                    expect_error(
                        InactiveProfileCustomerError,
                        get_customer_profile_row,
                        conn,
                        inactive_customer
                    ),
                    "Inactive customer profile rejected"
                )


                # SECTION 5: JSON deserialization

                check(
                    deserialize_profile_list(
                        "[]",
                        "allergens"
                    ) == [],
                    "Empty JSON list decoded"
                )


                check(
                    deserialize_profile_list(
                        '["peanut", "dairy"]',
                        "allergens"
                    ) == ["peanut", "dairy"],
                    "Allergen JSON list decoded"
                )


                check(
                    deserialize_profile_list(
                        '["mushroom"]',
                        "disliked_ingredients"
                    ) == ["mushroom"],
                    "Disliked ingredient list decoded"
                )


                invalid_json_values = [

                    None,

                    123,

                    [],

                    "",

                    "invalid-json",

                    "{}",

                    "null",

                    "123",

                    '"peanut"',

                    "[123]",

                    "[true]",

                    "[null]",

                    "[{}]",

                    "[[]]",

                    '["peanut", 123]',

                ]


                for value in invalid_json_values:

                    check(
                        expect_error(
                            ProfileDataIntegrityError,
                            deserialize_profile_list,
                            value,
                            "allergens"
                        ),
                        f"Invalid JSON rejected: {value!r}"
                    )


                # SECTION 6: Profile serialization

                profile = serialize_customer_profile(
                    row
                )


                check(
                    type(profile) is dict,
                    "Profile serialized to dictionary"
                )


                check(
                    len(profile) == 12,
                    "Serialized profile has twelve fields"
                )


                check(
                    profile["user_id"] == customer_one,
                    "Serialized customer identity verified"
                )


                check(
                    profile["allergens"] == [],
                    "Allergens serialized as list"
                )


                check(
                    profile["disliked_ingredients"] == [],
                    "Disliked ingredients serialized as list"
                )


                check(
                    profile["jain_only"] is False,
                    "Jain flag serialized as boolean"
                )


                check(
                    type(profile["max_spice"]) is int,
                    "Spice level serialized as integer"
                )


                check(
                    profile["preferred_budget"] is None,
                    "Empty budget preserved"
                )


                check(
                    type(profile["min_rating"]) is float,
                    "Rating serialized as float"
                )


                check(
                    bool(profile["created_at"]),
                    "Creation timestamp preserved"
                )


                check(
                    bool(profile["updated_at"]),
                    "Update timestamp preserved"
                )


                check(
                    expect_error(
                        CustomerProfileNotFoundError,
                        serialize_customer_profile,
                        None
                    ),
                    "Missing profile serialization rejected"
                )


                check(
                    expect_error(
                        ProfileDataIntegrityError,
                        serialize_customer_profile,
                        {}
                    ),
                    "Incomplete profile rejected"
                )


                # SECTION 7: Corrupted profile protection

                corrupted_cases = [

                    ("user_id", "invalid-id"),

                    ("allergens", "invalid-json"),

                    ("allergens", "{}"),

                    ("allergens", "[123]"),

                    ("disliked_ingredients", "null"),

                    ("jain_only", 2),

                    ("jain_only", "1"),

                    ("max_spice", -1),

                    ("max_spice", 6),

                    ("max_spice", 2.5),

                    ("preferred_budget", -100),

                    ("preferred_budget", "500"),

                    ("preferred_budget", float("inf")),

                    ("min_rating", 6),

                    ("min_rating", float("nan")),

                    ("diet", "unknown"),

                    ("preferred_city", "Hapur"),

                    ("preferred_platform", "unknown"),

                    ("created_at", ""),

                    ("updated_at", None),

                ]


                for field, value in corrupted_cases:

                    corrupted_row = dict(row)

                    corrupted_row[field] = value


                    check(
                        expect_error(
                            ProfileDataIntegrityError,
                            serialize_customer_profile,
                            corrupted_row
                        ),
                        f"Corrupted {field} rejected"
                    )


                incompatible_row = dict(row)

                incompatible_row["diet"] = "nonveg"

                incompatible_row["jain_only"] = 1


                check(
                    expect_error(
                        ProfileDataIntegrityError,
                        serialize_customer_profile,
                        incompatible_row
                    ),
                    "Incompatible Jain profile rejected"
                )


                inconsistent_row = dict(row)

                inconsistent_row["diet"] = ""

                inconsistent_row["jain_only"] = 1


                check(
                    expect_error(
                        ProfileDataIntegrityError,
                        serialize_customer_profile,
                        inconsistent_row
                    ),
                    "Noncanonical Jain profile rejected"
                )


                # SECTION 8: Preference extraction

                preferences = extract_profile_preferences(
                    profile
                )


                check(
                    len(preferences) == 9,
                    "Nine editable preferences extracted"
                )


                check(
                    preferences
                    == get_default_profile_preferences(),
                    "Extracted default preferences verified"
                )


                check(
                    "user_id" not in preferences,
                    "Customer identity excluded"
                )


                check(
                    "created_at" not in preferences,
                    "Creation timestamp excluded"
                )


                check(
                    "updated_at" not in preferences,
                    "Update timestamp excluded"
                )


                check(
                    expect_error(
                        ProfileDataIntegrityError,
                        extract_profile_preferences,
                        {}
                    ),
                    "Incomplete preference extraction rejected"
                )


                check(
                    expect_error(
                        ProfileDataIntegrityError,
                        extract_profile_preferences,
                        None
                    ),
                    "Invalid preference input rejected"
                )


                preferences["allergens"].append(
                    "peanut"
                )


                check(
                    profile["allergens"] == [],
                    "Extracted preferences are independent"
                )


                # SECTION 9: Database safety

                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM users"
                    ).fetchone()[0] == 3,
                    "Customer accounts unchanged"
                )


                check(
                    conn.execute(
                        "SELECT COUNT(*) FROM customer_profiles"
                    ).fetchone()[0] == 1,
                    "Profile retrieval does not create records"
                )


                check(
                    conn.execute(
                        "PRAGMA foreign_keys"
                    ).fetchone()[0] == 1,
                    "Foreign keys enabled"
                )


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


            finally:

                conn.close()


        finally:

            database.DB_PATH = original_db_path


    # SECTION 10: Cleanup and original database safety

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )


    check(
        not temporary_db_path.exists(),
        "Temporary database removed"
    )


    check(
        calculate_database_hash(original_db_path)
        == original_hash,
        "Original database file unchanged"
    )


    assert passed == 97, (
        f"Unexpected test count: {passed}"
    )


    print("\n" + "=" * 65)

    print(
        f"ALL {passed} PROFILE SERVICE FOUNDATION TESTS PASSED"
    )

    print("=" * 65)


if __name__ == "__main__":

    run_tests()