from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt

from fastapi.testclient import TestClient

from app.api import app
from app.database import get_connection
from app.user_service import register_user

from app.security import (
    create_access_token,
    JWT_SECRET_KEY,
    JWT_ALGORITHM
)


client = TestClient(app)

test_email = f"auth-test-{uuid4().hex}@example.com"

test_password = "TwiggySecurity@123"

user_id = None


def request_profile(token):
    return client.get(
        "/auth/me",
        headers={
            "Authorization": f"Bearer {token}"
        }
    )


try:
    # Create temporary customer

    user = register_user(
        "Security Test User",
        test_email,
        test_password
    )

    user_id = user["id"]

    valid_token = create_access_token(user_id)


    # Test 1: Missing token

    response = client.get("/auth/me")

    assert response.status_code == 401

    print("Test 1: Missing token - PASSED")


    # Test 2: Valid token

    response = request_profile(valid_token)

    assert response.status_code == 200

    assert response.json()["id"] == user_id

    assert "password_hash" not in response.json()

    assert "password" not in response.json()

    print("Test 2: Valid token - PASSED")


    # Test 3: Invalid token

    response = request_profile("invalid.jwt.token")

    assert response.status_code == 401

    print("Test 3: Invalid token - PASSED")


    # Test 4: Tampered token

    parts = valid_token.split(".")

    signature = parts[2]

    replacement = (
        "A" if signature[0] != "A" else "B"
    )

    parts[2] = replacement + signature[1:]

    tampered_token = ".".join(parts)

    response = request_profile(tampered_token)

    assert response.status_code == 401

    print("Test 4: Tampered token - PASSED")


    # Test 5: Expired token

    now = datetime.now(timezone.utc)

    expired_token = jwt.encode(
        {
            "sub": user_id,
            "iat": now - timedelta(minutes=10),
            "exp": now - timedelta(minutes=5),
            "type": "access"
        },
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM
    )

    response = request_profile(expired_token)

    assert response.status_code == 401

    print("Test 5: Expired token - PASSED")


    # Test 6: Nonexistent customer

    unknown_token = create_access_token(
        str(uuid4())
    )

    response = request_profile(unknown_token)

    assert response.status_code == 401

    print("Test 6: Nonexistent customer - PASSED")


    # Test 7: Inactive customer

    conn = get_connection()

    try:
        conn.execute(
            """
            UPDATE users
            SET is_active = 0
            WHERE id = ?
            """,
            (user_id,)
        )

        conn.commit()

    finally:
        conn.close()

    response = request_profile(valid_token)

    assert response.status_code == 401

    print("Test 7: Inactive customer - PASSED")


    # Test 8: Inactive customer login

    response = client.post(
        "/auth/login",
        data={
            "grant_type": "password",
            "username": test_email,
            "password": test_password
        }
    )

    assert response.status_code == 401

    print("Test 8: Inactive customer login - PASSED")


    print("\nALL 8 AUTHENTICATION SECURITY TESTS PASSED")


finally:
    # Remove temporary customer

    if user_id is not None:
        conn = get_connection()

        try:
            conn.execute(
                "DELETE FROM users WHERE id = ?",
                (user_id,)
            )

            conn.commit()

            print("Temporary test customer cleaned up.")

        finally:
            conn.close()

    client.close()