from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient

from regression_verified_registration import register_verified_test_customer

import app.database as database

from app.api import app

from app.database import (
    get_connection,
    create_users_table,
    create_customer_profile_tables,
)

from app.profile_validation import (
    get_default_profile_preferences,
)

from app.profile_service import (
    extract_profile_preferences,
)

from test_profile_service_foundation import (
    calculate_database_hash,
)

from test_update_customer_profile import (
    create_sample_preferences,
)

from test_complete_address import (
    create_sample_address,
)


def run_tests():

    if not __debug__:

        raise RuntimeError(
            "Assertions must be enabled."
        )

    passed = 0

    def check(condition, description):

        nonlocal passed

        assert condition, description

        passed += 1

        print(
            f"PASS {passed}: {description}",
            flush=True
        )

    def check_status(
        response,
        expected_status,
        description
    ):

        check(
            response.status_code == expected_status,
            (
                f"{description} | "
                f"Expected: {expected_status} | "
                f"Actual: {response.status_code} | "
                f"Response: {response.text}"
            )
        )

    print("\nPROTECTED PROFILE API TESTS")

    print("=" * 70)

    original_db_path = database.DB_PATH

    original_hash = calculate_database_hash(
        original_db_path
    )

    with TemporaryDirectory() as temporary_directory:

        temporary_db_path = (
            Path(temporary_directory)
            / "protected_profile_api_test.db"
        )

        try:

            database.DB_PATH = temporary_db_path

            create_users_table()

            create_customer_profile_tables()

            with TestClient(app) as client:

                # ==================================
                # REGISTER TEST CUSTOMERS
                # ==================================

                password = "Twiggy-Test-Only-2026!"

                email_one = (
                    f"customer1-{uuid4().hex}@example.com"
                )

                email_two = (
                    f"customer2-{uuid4().hex}@example.com"
                )

                registration_one = register_verified_test_customer(
                    client,
                    expected_database=temporary_db_path,
                    json={
                        "full_name": "Test Customer One",
                        "email": email_one,
                        "password": password,
                    }
                )

                check_status(
                    registration_one,
                    201,
                    "First test customer registered"
                )

                customer_one = registration_one.json()[
                    "user"
                ]

                user_one = customer_one["id"]

                check(
                    "password_hash" not in customer_one
                    and "password" not in customer_one,
                    "Registration excludes sensitive fields"
                )

                registration_two = register_verified_test_customer(
                    client,
                    expected_database=temporary_db_path,
                    json={
                        "full_name": "Test Customer Two",
                        "email": email_two,
                        "password": password,
                    }
                )

                check_status(
                    registration_two,
                    201,
                    "Second test customer registered"
                )

                user_two = registration_two.json()[
                    "user"
                ]["id"]

                # ==================================
                # AUTHENTICATION
                # ==================================

                login_one = client.post(
                    "/auth/login",
                    data={
                        "username": email_one,
                        "password": password,
                    }
                )

                check_status(
                    login_one,
                    200,
                    "First customer authenticated"
                )

                token_one = login_one.json()[
                    "access_token"
                ]

                check(
                    login_one.json()["token_type"] == "bearer"
                    and bool(token_one),
                    "Valid bearer token issued"
                )

                login_two = client.post(
                    "/auth/login",
                    data={
                        "username": email_two,
                        "password": password,
                    }
                )

                check_status(
                    login_two,
                    200,
                    "Second customer authenticated"
                )

                token_two = login_two.json()[
                    "access_token"
                ]

                headers_one = {
                    "Authorization": f"Bearer {token_one}"
                }

                headers_two = {
                    "Authorization": f"Bearer {token_two}"
                }

                invalid_login = client.post(
                    "/auth/login",
                    data={
                        "username": email_one,
                        "password": "incorrect-password",
                    }
                )

                check_status(
                    invalid_login,
                    401,
                    "Incorrect password rejected"
                )

                current_user = client.get(
                    "/auth/me",
                    headers=headers_one
                )

                check(
                    current_user.status_code == 200
                    and current_user.json()["id"] == user_one,
                    "JWT resolves correct customer"
                )

                # ==================================
                # UNAUTHENTICATED API PROTECTION
                # ==================================

                random_address = str(uuid4())

                protected_routes = [

                    (
                        "GET",
                        "/profile",
                        None
                    ),

                    (
                        "PUT",
                        "/profile",
                        create_sample_preferences()
                    ),

                    (
                        "PATCH",
                        "/profile",
                        {"preferred_budget": 500}
                    ),

                    (
                        "POST",
                        "/profile/reset",
                        {"confirm": True}
                    ),

                    (
                        "GET",
                        "/profile/context",
                        None
                    ),

                    (
                        "GET",
                        "/profile/addresses",
                        None
                    ),

                    (
                        "POST",
                        "/profile/addresses",
                        create_sample_address()
                    ),

                    (
                        "GET",
                        "/profile/addresses/default",
                        None
                    ),

                    (
                        "GET",
                        f"/profile/addresses/{random_address}",
                        None
                    ),

                    (
                        "PATCH",
                        f"/profile/addresses/{random_address}",
                        {"label": "Office"}
                    ),

                    (
                        "PATCH",
                        f"/profile/addresses/{random_address}/default",
                        None
                    ),

                    (
                        "DELETE",
                        f"/profile/addresses/{random_address}",
                        None
                    ),

                ]

                for method, route, payload in protected_routes:

                    arguments = {}

                    if payload is not None:

                        arguments["json"] = payload

                    response = client.request(
                        method,
                        route,
                        **arguments
                    )

                    check_status(
                        response,
                        401,
                        f"Unauthenticated {method} {route} rejected"
                    )

                # ==================================
                # INVALID AND TAMPERED JWT
                # ==================================

                invalid_token = client.get(
                    "/profile",
                    headers={
                        "Authorization": "Bearer invalid.token"
                    }
                )

                check_status(
                    invalid_token,
                    401,
                    "Invalid JWT rejected"
                )

                parts = token_one.split(".")

                signature = parts[2]

                replacement = (
                    "A"
                    if signature[0] != "A"
                    else "B"
                )

                parts[2] = replacement + signature[1:]

                tampered_token = ".".join(parts)

                tampered_response = client.get(
                    "/profile",
                    headers={
                        "Authorization": f"Bearer {tampered_token}"
                    }
                )

                check_status(
                    tampered_response,
                    401,
                    "Tampered JWT rejected"
                )

                # ==================================
                # CUSTOMER PROFILE INITIALIZATION
                # ==================================

                profile_response = client.get(
                    "/profile",
                    headers=headers_one
                )

                check_status(
                    profile_response,
                    200,
                    "Customer profile retrieved"
                )

                initial_profile = profile_response.json()

                check(
                    initial_profile["user_id"] == user_one,
                    "Profile belongs to authenticated customer"
                )

                check(
                    extract_profile_preferences(
                        initial_profile
                    ) == get_default_profile_preferences(),
                    "Default preferences correctly initialized"
                )

                check(
                    profile_response.headers.get(
                        "Cache-Control"
                    ) == "no-store",
                    "Private profile caching disabled"
                )

                second_profile = client.get(
                    "/profile",
                    headers=headers_two
                )

                check(
                    second_profile.status_code == 200
                    and second_profile.json()["user_id"] == user_two,
                    "Second customer profile isolated"
                )

                original_second_profile = (
                    second_profile.json()
                )

                # ==================================
                # COMPLETE PROFILE UPDATE
                # ==================================

                preferences = create_sample_preferences()

                complete_update = client.put(
                    "/profile",
                    headers=headers_one,
                    json=preferences
                )

                check_status(
                    complete_update,
                    200,
                    "Complete profile update accepted"
                )

                check(
                    extract_profile_preferences(
                        complete_update.json()
                    ) == preferences,
                    "All submitted preferences persisted"
                )

                # ==================================
                # PARTIAL UPDATE
                # ==================================

                partial_update = client.patch(
                    "/profile",
                    headers=headers_one,
                    json={
                        "preferred_budget": 750
                    }
                )

                check_status(
                    partial_update,
                    200,
                    "Partial profile update accepted"
                )

                expected_preferences = dict(
                    preferences
                )

                expected_preferences[
                    "preferred_budget"
                ] = 750.0

                check(
                    extract_profile_preferences(
                        partial_update.json()
                    ) == expected_preferences,
                    "Unsubmitted preferences preserved"
                )

                profile_before_invalid_updates = (
                    partial_update.json()
                )

                # ==================================
                # INVALID PROFILE INPUTS
                # ==================================

                invalid_updates = [

                    {
                        "user_id": user_two
                    },

                    {
                        "is_active": False
                    },

                    {
                        "password_hash": "invalid"
                    },

                    {
                        "jain_only": ""
                    },

                    {
                        "preferred_budget": -500
                    },

                    {
                        "min_rating": 6
                    },

                    {
                        "max_spice": 10
                    },

                    {
                        "unknown_field": "invalid"
                    },

                ]

                for invalid_update in invalid_updates:

                    response = client.patch(
                        "/profile",
                        headers=headers_one,
                        json=invalid_update
                    )

                    check_status(
                        response,
                        422,
                        f"Invalid profile fields rejected: "
                        f"{list(invalid_update.keys())}"
                    )

                incomplete_update = client.put(
                    "/profile",
                    headers=headers_one,
                    json={
                        "preferred_budget": 400
                    }
                )

                check_status(
                    incomplete_update,
                    422,
                    "Incomplete full profile update rejected"
                )

                check(
                    client.get(
                        "/profile",
                        headers=headers_one
                    ).json()
                    == profile_before_invalid_updates,
                    "Rejected requests preserve original preferences"
                )

                check(
                    client.get(
                        "/profile",
                        headers=headers_two
                    ).json()
                    == original_second_profile,
                    "Customer profiles remain separate"
                )

                # ==================================
                # CUSTOMER CONTEXT
                # ==================================

                context_response = client.get(
                    "/profile/context",
                    headers=headers_one
                )

                check(
                    context_response.status_code == 200
                    and context_response.json()[
                        "effective_city"
                    ] == preferences["preferred_city"]
                    and context_response.json()[
                        "default_address"
                    ] is None,
                    "Context uses preferred city without address"
                )

                default_response = client.get(
                    "/profile/addresses/default",
                    headers=headers_one
                )

                check(
                    default_response.status_code == 200
                    and default_response.json()[
                        "default_address"
                    ] is None,
                    "Missing default address handled safely"
                )

                # ==================================
                # CREATE CUSTOMER DELIVERY ADDRESSES
                # ==================================

                home_input = create_sample_address()

                home_input.update(
                    {
                        "label": "Home",
                        "city": "Delhi",
                        "state": "Delhi",
                        "postal_code": "110001",
                        "latitude": 28.6139,
                        "longitude": 77.2090,
                    }
                )

                home_response = client.post(
                    "/profile/addresses",
                    headers=headers_one,
                    json=home_input
                )

                check_status(
                    home_response,
                    201,
                    "Home address created"
                )

                home = home_response.json()

                home_id = home["id"]

                check(
                    home["user_id"] == user_one,
                    "Address owner derived from JWT"
                )

                office_input = create_sample_address()

                office_input.update(
                    {
                        "label": "Office",
                        "city": "Mumbai",
                        "state": "Maharashtra",
                        "postal_code": "400001",
                        "latitude": 19.0760,
                        "longitude": 72.8777,
                    }
                )

                office_response = client.post(
                    "/profile/addresses",
                    headers=headers_one,
                    json=office_input
                )

                check_status(
                    office_response,
                    201,
                    "Office address created"
                )

                office_id = office_response.json()["id"]

                addresses_response = client.get(
                    "/profile/addresses",
                    headers=headers_one
                )

                check(
                    addresses_response.status_code == 200
                    and addresses_response.json()[
                        "total_addresses"
                    ] == 2,
                    "Customer address list verified"
                )

                # ==================================
                # DEFAULT ADDRESS
                # ==================================

                default_update = client.patch(
                    f"/profile/addresses/{office_id}/default",
                    headers=headers_one
                )

                check_status(
                    default_update,
                    200,
                    "Default delivery address switched"
                )

                default_address = client.get(
                    "/profile/addresses/default",
                    headers=headers_one
                )

                check(
                    default_address.status_code == 200
                    and default_address.json()[
                        "default_address"
                    ]["id"] == office_id,
                    "Default address retrieval verified"
                )

                home_lookup = client.get(
                    f"/profile/addresses/{home_id}",
                    headers=headers_one
                )

                check(
                    home_lookup.status_code == 200
                    and home_lookup.json()["id"] == home_id,
                    "Owned address retrieved successfully"
                )

                home_update = client.patch(
                    f"/profile/addresses/{home_id}",
                    headers=headers_one,
                    json={
                        "label": "College"
                    }
                )

                check(
                    home_update.status_code == 200
                    and home_update.json()["label"] == "College",
                    "Owned address updated successfully"
                )

                context_response = client.get(
                    "/profile/context",
                    headers=headers_one
                )

                check(
                    context_response.status_code == 200
                    and context_response.json()[
                        "effective_city"
                    ] == "Mumbai"
                    and context_response.json()[
                        "eta_available"
                    ] is True,
                    "Default delivery context and ETA verified"
                )

                # ==================================
                # CROSS-CUSTOMER SECURITY
                # ==================================

                other_addresses = client.get(
                    "/profile/addresses",
                    headers=headers_two
                )

                check(
                    other_addresses.status_code == 200
                    and other_addresses.json()[
                        "total_addresses"
                    ] == 0,
                    "Other customer cannot see saved addresses"
                )

                unauthorized_operations = [

                    (
                        "GET",
                        f"/profile/addresses/{office_id}",
                        None
                    ),

                    (
                        "PATCH",
                        f"/profile/addresses/{office_id}",
                        {
                            "label": "College"
                        }
                    ),

                    (
                        "PATCH",
                        f"/profile/addresses/{office_id}/default",
                        None
                    ),

                    (
                        "DELETE",
                        f"/profile/addresses/{office_id}",
                        None
                    ),

                ]

                for method, route, payload in unauthorized_operations:

                    arguments = {
                        "headers": headers_two
                    }

                    if payload is not None:

                        arguments["json"] = payload

                    response = client.request(
                        method,
                        route,
                        **arguments
                    )

                    check_status(
                        response,
                        404,
                        f"Cross-customer {method} rejected"
                    )

                forged_address = create_sample_address()

                forged_address["user_id"] = user_two

                forged_response = client.post(
                    "/profile/addresses",
                    headers=headers_one,
                    json=forged_address
                )

                check_status(
                    forged_response,
                    422,
                    "Forged address ownership rejected"
                )

                legitimate_address = client.get(
                    f"/profile/addresses/{office_id}",
                    headers=headers_one
                )

                check(
                    legitimate_address.status_code == 200
                    and legitimate_address.json()[
                        "label"
                    ] == "Office",
                    "Unauthorized requests preserve legitimate address"
                )

                # ==================================
                # RESET CONFIRMATION
                # ==================================

                reset_attempts = [

                    (
                        {"confirm": False},
                        400
                    ),

                    (
                        {"confirm": "true"},
                        400
                    ),

                    (
                        {},
                        422
                    ),

                    (
                        {
                            "confirm": True,
                            "user_id": user_two
                        },
                        422
                    ),

                ]

                for payload, expected_status in reset_attempts:

                    response = client.post(
                        "/profile/reset",
                        headers=headers_one,
                        json=payload
                    )

                    check_status(
                        response,
                        expected_status,
                        "Invalid reset request rejected"
                    )

                check(
                    client.get(
                        "/profile",
                        headers=headers_one
                    ).json()
                    == profile_before_invalid_updates,
                    "Unconfirmed reset preserves preferences"
                )

                addresses_before_reset = client.get(
                    "/profile/addresses",
                    headers=headers_one
                ).json()

                confirmed_reset = client.post(
                    "/profile/reset",
                    headers=headers_one,
                    json={
                        "confirm": True
                    }
                )

                check_status(
                    confirmed_reset,
                    200,
                    "Confirmed profile reset accepted"
                )

                reset_profile = confirmed_reset.json()

                check(
                    extract_profile_preferences(
                        reset_profile
                    ) == get_default_profile_preferences(),
                    "Reset restores all default preferences"
                )

                check(
                    reset_profile["user_id"] == user_one
                    and reset_profile["created_at"]
                    == initial_profile["created_at"],
                    "Customer identity and creation time preserved"
                )

                check(
                    client.get(
                        "/profile/addresses",
                        headers=headers_one
                    ).json() == addresses_before_reset,
                    "Profile reset preserves saved addresses"
                )

                # ==================================
                # ADDRESS DELETION
                # ==================================

                delete_home = client.delete(
                    f"/profile/addresses/{home_id}",
                    headers=headers_one
                )

                check(
                    delete_home.status_code == 200
                    and delete_home.json()["deleted"] is True,
                    "Owned home address deleted"
                )

                deleted_home = client.get(
                    f"/profile/addresses/{home_id}",
                    headers=headers_one
                )

                check_status(
                    deleted_home,
                    404,
                    "Deleted address no longer accessible"
                )

                delete_office = client.delete(
                    f"/profile/addresses/{office_id}",
                    headers=headers_one
                )

                check(
                    delete_office.status_code == 200
                    and delete_office.json()["deleted"] is True,
                    "Default address deleted"
                )

                empty_context = client.get(
                    "/profile/context",
                    headers=headers_one
                )

                check(
                    empty_context.status_code == 200
                    and empty_context.json()[
                        "default_address"
                    ] is None
                    and empty_context.json()[
                        "eta_available"
                    ] is False,
                    "Context updated after address deletion"
                )

                # ==================================
                # ACCOUNT DEACTIVATION
                # ==================================

                conn = get_connection()

                try:

                    conn.execute(
                        """
                        UPDATE users
                        SET is_active = 0
                        WHERE id = ?
                        """,
                        (user_one,)
                    )

                    conn.commit()

                finally:

                    conn.close()

                inactive_profile = client.get(
                    "/profile",
                    headers=headers_one
                )

                check_status(
                    inactive_profile,
                    401,
                    "Existing token rejected after account deactivation"
                )

                inactive_addresses = client.get(
                    "/profile/addresses",
                    headers=headers_one
                )

                check_status(
                    inactive_addresses,
                    401,
                    "Inactive customer address access rejected"
                )

                other_customer = client.get(
                    "/profile",
                    headers=headers_two
                )

                check(
                    other_customer.status_code == 200
                    and other_customer.json()
                    == original_second_profile,
                    "Other active customer remains unaffected"
                )

                # ==================================
                # ACCOUNT REACTIVATION
                # ==================================

                conn = get_connection()

                try:

                    conn.execute(
                        """
                        UPDATE users
                        SET is_active = 1
                        WHERE id = ?
                        """,
                        (user_one,)
                    )

                    conn.commit()

                finally:

                    conn.close()

                check(
                    client.get(
                        "/profile",
                        headers=headers_one
                    ).json() == reset_profile,
                    "Reactivated customer profile preserved"
                )

            # ==================================
            # DATABASE INTEGRITY
            # ==================================

            conn = get_connection()

            try:

                check(
                    conn.execute(
                        "PRAGMA foreign_keys"
                    ).fetchone()[0] == 1,
                    "Foreign key enforcement enabled"
                )

                check(
                    conn.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0] == "ok",
                    "API database integrity verified"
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

    # ==========================================
    # ORIGINAL DATABASE PROTECTION
    # ==========================================

    check(
        database.DB_PATH == original_db_path,
        "Original database path restored"
    )

    check(
        not temporary_db_path.exists(),
        "Temporary API database removed"
    )

    check(
        calculate_database_hash(
            original_db_path
        ) == original_hash,
        "Original database remains unchanged"
    )

    print("=" * 70)

    print(
        f"ALL {passed} PROTECTED PROFILE API TESTS PASSED"
    )

    print("=" * 70)


if __name__ == "__main__":

    run_tests()
