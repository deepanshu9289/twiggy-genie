from uuid import uuid4

from app.database import get_connection

from app.user_service import (
    register_user,
    authenticate_user,
    get_user_by_id,
    get_user_by_email
)


test_name = "Twiggy Test User"

test_email = f"test-{uuid4().hex}@example.com"

test_password = "Twiggy@12345"

user_id = None


try:

    # Test 1: User registration

    user = register_user(
        test_name,
        test_email,
        test_password
    )

    user_id = user["id"]

    assert user["email"] == test_email

    print("Test 1: User registration - PASSED")


    # Test 2: Password protection

    stored_user = get_user_by_email(test_email)

    assert stored_user["password_hash"] != test_password

    assert stored_user["password_hash"].startswith(
        "$argon2id$"
    )

    assert "password_hash" not in user

    print("Test 2: Password protection - PASSED")


    # Test 3: Duplicate email prevention

    try:

        register_user(
            test_name,
            test_email,
            test_password
        )

    except ValueError as error:

        assert "already registered" in str(error)

    else:

        raise AssertionError(
            "Duplicate registration was allowed."
        )

    print("Test 3: Duplicate email - PASSED")


    # Test 4: Correct login

    logged_in_user = authenticate_user(
        test_email,
        test_password
    )

    assert logged_in_user is not None

    assert logged_in_user["id"] == user_id

    print("Test 4: Correct login - PASSED")


    # Test 5: Incorrect password

    assert authenticate_user(
        test_email,
        "WrongPassword"
    ) is None

    print("Test 5: Incorrect password - PASSED")


    # Test 6: Unknown customer

    assert authenticate_user(
        f"unknown-{uuid4().hex}@example.com",
        test_password
    ) is None

    print("Test 6: Unknown customer - PASSED")


    # Test 7: User retrieval

    retrieved_user = get_user_by_id(user_id)

    assert retrieved_user is not None

    assert retrieved_user["id"] == user_id

    assert "password_hash" not in retrieved_user

    print("Test 7: User retrieval - PASSED")


    print("\nALL 7 USER SERVICE TESTS PASSED")


finally:

    # Remove only the temporary test account

    conn = get_connection()

    try:

        conn.execute(
            "DELETE FROM users WHERE email = ?",
            (test_email,)
        )

        conn.commit()

        print("Temporary test account cleaned up.")

    finally:

        conn.close()