import sqlite3
from uuid import uuid4

from email_validator import (
    validate_email,
    EmailNotValidError
)

from app.database import get_connection

from app.security import (
    hash_password,
    verify_password
)


# Dummy hash for unsuccessful login attempts
DUMMY_PASSWORD_HASH = hash_password(uuid4().hex)


# Normalize and validate email
def normalize_email(email: str) -> str:

    try:
        result = validate_email(
            email.strip(),
            check_deliverability=False
        )

        return result.normalized.lower()

    except EmailNotValidError:
        raise ValueError("Invalid email address.")


# Retrieve user by email
def get_user_by_email(email: str):

    email = normalize_email(email)

    conn = get_connection()

    try:

        user = conn.execute("""
            SELECT *
            FROM users
            WHERE email = ?
        """, (email,)).fetchone()

        return dict(user) if user else None

    finally:
        conn.close()


# Retrieve public user information by ID
def get_user_by_id(user_id: str):

    conn = get_connection()

    try:

        user = conn.execute("""
            SELECT
                id,
                full_name,
                email,
                is_active,
                created_at,
                updated_at
            FROM users
            WHERE id = ?
        """, (user_id,)).fetchone()

        if user is None:
            return None

        result = dict(user)

        result["is_active"] = bool(
            result["is_active"]
        )

        return result

    finally:
        conn.close()


# Register a new customer
def register_user(
    full_name: str,
    email: str,
    password: str
):

    full_name = full_name.strip()
    email = normalize_email(email)

    if not 2 <= len(full_name) <= 100:
        raise ValueError(
            "Name must contain 2 to 100 characters."
        )

    if not 8 <= len(password) <= 128:
        raise ValueError(
            "Password must contain 8 to 128 characters."
        )

    if get_user_by_email(email):
        raise ValueError(
            "Email already registered."
        )

    user_id = str(uuid4())

    hashed_password = hash_password(password)

    conn = get_connection()

    try:

        conn.execute("""
            INSERT INTO users (
                id,
                full_name,
                email,
                password_hash
            )
            VALUES (?, ?, ?, ?)
        """, (
            user_id,
            full_name,
            email,
            hashed_password
        ))

        conn.commit()

    except sqlite3.IntegrityError:

        conn.rollback()

        raise ValueError(
            "Unable to register user. Email may already exist."
        )

    finally:
        conn.close()

    return get_user_by_id(user_id)


# Authenticate customer
def authenticate_user(
    email: str,
    password: str
):

    if not 1 <= len(password) <= 128:
        return None

    try:
        user = get_user_by_email(email)

    except ValueError:
        user = None

    if user is None:

        verify_password(
            password,
            DUMMY_PASSWORD_HASH
        )

        return None

    password_valid = verify_password(
        password,
        user["password_hash"]
    )

    if not password_valid:
        return None

    if not user["is_active"]:
        return None

    return get_user_by_id(user["id"])