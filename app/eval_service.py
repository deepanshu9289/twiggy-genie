
import os
import time
import hmac
import hashlib
import secrets

from uuid import uuid4

from typing import Literal

from pydantic import BaseModel, Field, ConfigDict

from app.security import (
    hash_password,
    JWT_SECRET_KEY
)

from app.transaction_manager import (
    database_transaction
)

from app.profile_validation import (
    get_default_profile_preferences,
    validate_complete_profile
)

from app.profile_service import (
    write_customer_profile_preferences,
    get_customer_profile_row,
    read_customer_context
)

from app.mcp_catalog import (
    normalize_catalog_city
)

from app.mcp_security import (
    create_mcp_access_token_for_connection
)


# ==========================================
# EVALUATION CONFIGURATION
# ==========================================


EVALUATION_ENABLED = (
    os.getenv(
        "TWIGGY_EVAL_ENABLED",
        "true"
    ).lower() in (
        "true",
        "1",
        "yes"
    )
)


EVAL_CLIENT_HOURLY_LIMIT = 120

EVAL_GLOBAL_DAILY_LIMIT = 2000


CITY_ADDRESS_METADATA = {
    "Delhi": ("Delhi", "110001"),

    "Mumbai": ("Maharashtra", "400001"),

    "Bengaluru": ("Karnataka", "560001"),

    "Hyderabad": ("Telangana", "500001"),

    "Chennai": ("Tamil Nadu", "600001"),

    "Pune": ("Maharashtra", "411001")
}


# ==========================================
# EVALUATION EXCEPTIONS
# ==========================================


class EvaluationError(ValueError):
    pass


class EvaluationDisabledError(EvaluationError):
    pass


class EvaluationRateLimitError(EvaluationError):
    pass


# ==========================================
# EXACT COMPETITION REQUEST MODEL
# ==========================================


class EvaluationProfile(BaseModel):

    model_config = ConfigDict(
        extra="forbid"
    )

    diet: Literal[
        "veg",
        "jain",
        "eggetarian",
        "nonveg"
    ]

    allergens: list[str] = Field(
        default_factory=list,
        max_length=50
    )

    city: str = Field(
        strict=True,
        min_length=1,
        max_length=100
    )

    budget: float = Field(
        strict=True,
        gt=0,
        allow_inf_nan=False
    )


# ==========================================
# REQUESTER PRIVACY
# ==========================================


def hash_requester(client_host):

    return hmac.new(
        JWT_SECRET_KEY.encode("utf-8"),

        client_host.encode("utf-8"),

        hashlib.sha256
    ).hexdigest()


# ==========================================
# EVALUATION RATE LIMITS
# ==========================================


def verify_evaluation_rate_limits(
    conn,
    requester_hash
):

    now = int(time.time())

    client_requests = conn.execute(
        """
        SELECT COUNT(*)

        FROM evaluation_customers

        WHERE requester_hash = ?
        AND created_at >= ?
        """,
        (
            requester_hash,
            now - 3600
        )
    ).fetchone()[0]

    if client_requests >= EVAL_CLIENT_HOURLY_LIMIT:

        raise EvaluationRateLimitError(
            "Evaluation token rate limit exceeded."
        )

    total_requests = conn.execute(
        """
        SELECT COUNT(*)

        FROM evaluation_customers

        WHERE created_at >= ?
        """,
        (now - 86400,)
    ).fetchone()[0]

    if total_requests >= EVAL_GLOBAL_DAILY_LIMIT:

        raise EvaluationRateLimitError(
            "Daily evaluation capacity reached."
        )


# ==========================================
# BUILD CUSTOMER PREFERENCES
# ==========================================


def build_evaluation_preferences(
    request,
    city
):

    diet_map = {
        "veg": "veg",
        "jain": "veg",
        "eggetarian": "egg",
        "nonveg": "nonveg"
    }

    preferences = get_default_profile_preferences()

    preferences.update({
        "preferred_city": city,

        "diet": diet_map[
            request.diet
        ],

        "jain_only": (
            request.diet == "jain"
        ),

        "allergens": request.allergens,

        "preferred_budget": request.budget,

        "preferred_platform": "twiggy"
    })

    return validate_complete_profile(
        preferences
    )


# ==========================================
# SYNTHETIC DELIVERY LOCATION
# ==========================================


def create_evaluation_address(
    conn,
    user_id,
    city
):

    metadata = CITY_ADDRESS_METADATA.get(
        city
    )

    if metadata is None:

        raise EvaluationError(
            "Evaluation city is unsupported."
        )

    state, postal_code = metadata

    coordinates = conn.execute(
        """
        SELECT
            AVG(lat) AS latitude,
            AVG(lng) AS longitude

        FROM restaurants

        WHERE lower(city) = lower(?)

        AND lat BETWEEN -90 AND 90

        AND lng BETWEEN -180 AND 180
        """,
        (city,)
    ).fetchone()

    if (
        coordinates["latitude"] is None
        or coordinates["longitude"] is None
    ):

        raise EvaluationError(
            "No dataset location is available "
            "for the requested city."
        )

    latitude = round(
        coordinates["latitude"],
        6
    )

    longitude = round(
        coordinates["longitude"],
        6
    )

    address_id = str(uuid4())

    conn.execute(
        """
        INSERT INTO customer_addresses (
            id,
            user_id,
            label,
            recipient_name,
            phone,
            address_line1,
            address_line2,
            landmark,
            city,
            state,
            postal_code,
            latitude,
            longitude,
            is_default
        )
        VALUES (
            ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?
        )
        """,
        (
            address_id,
            user_id,
            "Home",
            "Evaluation Customer",
            "9999999999",
            "SIMULATION ONLY - Evaluation Location",
            "",
            "",
            city,
            state,
            postal_code,
            latitude,
            longitude,
            1
        )
    )


# ==========================================
# CREATE FRESH EVALUATION CUSTOMER
# ==========================================


def create_evaluation_token(
    request,
    client_host
):

    if not EVALUATION_ENABLED:

        raise EvaluationDisabledError(
            "Evaluation token issuance is disabled."
        )

    city = normalize_catalog_city(
        request.city
    )

    if not city:

        raise EvaluationError(
            "Evaluation city is required."
        )

    preferences = build_evaluation_preferences(
        request,
        city
    )

    requester_hash = hash_requester(
        client_host
    )

    # Preliminary limit check before
    # password hashing.

    with database_transaction() as conn:

        verify_evaluation_rate_limits(
            conn,
            requester_hash
        )

    user_id = str(uuid4())

    email = (
        f"eval-{uuid4().hex}@example.com"
    )

    password_hash = hash_password(
        secrets.token_urlsafe(48)
    )

    with database_transaction(
        write=True
    ) as conn:

        # Recheck within the write transaction
        # to prevent concurrent rate-limit bypass.

        verify_evaluation_rate_limits(
            conn,
            requester_hash
        )

        conn.execute(
            """
            INSERT INTO users (
                id,
                full_name,
                email,
                password_hash
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                user_id,
                "Evaluation Customer",
                email,
                password_hash
            )
        )

        write_customer_profile_preferences(
            conn,
            user_id,
            preferences
        )

        conn.execute(
            """
            INSERT INTO evaluation_customers (
                user_id,
                diet_mode,
                requester_hash,
                created_at
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                user_id,
                request.diet,
                requester_hash,
                int(time.time())
            )
        )

        create_evaluation_address(
            conn,
            user_id,
            city
        )

        profile_row = get_customer_profile_row(
            conn,
            user_id
        )

        # Reuse our existing profile and address
        # serialization/ownership verification.

        context = read_customer_context(
            conn,
            user_id,
            profile_row
        )

        if (
            not context["has_default_address"]
            or not context["eta_available"]
            or context["effective_city"] != city
        ):

            raise EvaluationError(
                "Evaluation address verification failed."
            )

        token = (
            create_mcp_access_token_for_connection(
                conn,
                user_id
            )
        )

        return {
            "token": token
        }
