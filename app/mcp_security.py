
import os
import asyncio
import secrets

from datetime import datetime, timedelta, timezone

from urllib.parse import urlsplit

import jwt

from pydantic import AnyHttpUrl

from mcp.server.auth.provider import (
    AccessToken,
    TokenVerifier
)

from mcp.server.auth.middleware.auth_context import (
    get_access_token
)

from app.security import (
    JWT_SECRET_KEY,
    JWT_ALGORITHM
)

from app.transaction_manager import (
    database_transaction
)

from app.profile_service import (
    ensure_active_profile_customer,
    normalize_profile_user_id,
    InvalidProfileCustomerError,
    ProfileCustomerNotFoundError,
    InactiveProfileCustomerError
)


# ==========================================
# MCP SECURITY CONFIGURATION
# ==========================================


def validate_public_base_url(value):

    try:

        parsed = urlsplit(value)

        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):

            raise ValueError()

        if (
            parsed.scheme == "http"
            and parsed.hostname not in (
                "localhost",
                "127.0.0.1",
                "::1"
            )
        ):

            raise ValueError()

        return str(
            AnyHttpUrl(value)
        ).rstrip("/")

    except (ValueError, TypeError) as error:

        raise RuntimeError(
            "Invalid TWIGGY_PUBLIC_BASE_URL. "
            "Use HTTPS for public deployment."
        ) from error


MCP_PUBLIC_BASE_URL = validate_public_base_url(
    os.getenv(
        "TWIGGY_PUBLIC_BASE_URL",
        "http://127.0.0.1:8000"
    )
)

MCP_ISSUER_URL = (
    MCP_PUBLIC_BASE_URL + "/"
)

MCP_RESOURCE_URL = (
    MCP_PUBLIC_BASE_URL + "/mcp"
)

MCP_SCOPE = "twiggy:commerce"

MCP_TOKEN_TYPE = "mcp_access"

MCP_CLIENT_ID = "twiggy-direct-bearer"

MCP_TOKEN_EXPIRE_MINUTES = int(
    os.getenv(
        "MCP_TOKEN_EXPIRE_MINUTES",
        "60"
    )
)

if not 1 <= MCP_TOKEN_EXPIRE_MINUTES <= 1440:

    raise RuntimeError(
        "MCP token expiry must be between "
        "1 and 1440 minutes."
    )


# ==========================================
# MCP AUTHENTICATION ERROR
# ==========================================


class MCPAuthenticationError(Exception):

    pass


# ==========================================
# CREATE MCP-SPECIFIC JWT
# ==========================================



def create_mcp_access_token_for_connection(
    conn,
    user_id
):

    user_id = ensure_active_profile_customer(
        conn,
        user_id
    )

    now = datetime.now(timezone.utc)

    expires_at = now + timedelta(
        minutes=MCP_TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": user_id,

        "iss": MCP_ISSUER_URL,

        "aud": MCP_RESOURCE_URL,

        "iat": now,

        "exp": expires_at,

        "jti": secrets.token_urlsafe(24),

        "type": MCP_TOKEN_TYPE,

        "scope": MCP_SCOPE,

        "client_id": MCP_CLIENT_ID
    }

    return jwt.encode(
        payload,
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM
    )


def create_mcp_access_token(user_id):

    with database_transaction() as conn:

        return create_mcp_access_token_for_connection(
            conn,
            user_id
        )


# ==========================================
# VALIDATE MCP JWT
# ==========================================


def decode_mcp_access_token(token):

    if (
        not isinstance(token, str)
        or not token
        or len(token) > 8192
    ):

        return None

    try:

        payload = jwt.decode(
            token,

            JWT_SECRET_KEY,

            algorithms=[JWT_ALGORITHM],

            audience=MCP_RESOURCE_URL,

            issuer=MCP_ISSUER_URL,

            options={
                "require": [
                    "sub",
                    "iss",
                    "aud",
                    "iat",
                    "exp",
                    "jti",
                    "type",
                    "scope",
                    "client_id"
                ],

                "strict_aud": True
            }
        )

        if payload["type"] != MCP_TOKEN_TYPE:

            return None

        if payload["scope"] != MCP_SCOPE:

            return None

        if payload["client_id"] != MCP_CLIENT_ID:

            return None

        if (
            not isinstance(payload["jti"], str)
            or not payload["jti"]
        ):

            return None

        if (
            type(payload["iat"]) is not int
            or type(payload["exp"]) is not int
            or payload["exp"] <= payload["iat"]
        ):

            return None

        normalized_user_id = (
            normalize_profile_user_id(
                payload["sub"]
            )
        )

        if normalized_user_id != payload["sub"]:

            return None

        return payload

    except (
        jwt.InvalidTokenError,
        InvalidProfileCustomerError
    ):

        return None


# ==========================================
# AUTHENTICATE MCP CUSTOMER
# ==========================================


def authenticate_mcp_token(token):

    payload = decode_mcp_access_token(
        token
    )

    if payload is None:

        return None

    try:

        with database_transaction() as conn:

            ensure_active_profile_customer(
                conn,
                payload["sub"]
            )

    except (
        InvalidProfileCustomerError,
        ProfileCustomerNotFoundError,
        InactiveProfileCustomerError
    ):

        return None

    return payload


# ==========================================
# OFFICIAL MCP TOKEN VERIFIER
# ==========================================


class TwiggyMCPTokenVerifier(TokenVerifier):

    async def verify_token(
        self,
        token: str
    ) -> AccessToken | None:

        payload = await asyncio.to_thread(
            authenticate_mcp_token,
            token
        )

        if payload is None:

            return None

        return AccessToken(
            token=token,

            client_id=payload["client_id"],

            scopes=[
                payload["scope"]
            ],

            expires_at=payload["exp"],

            resource=MCP_RESOURCE_URL
        )


# ==========================================
# AUTHENTICATED MCP TOOL IDENTITY
# ==========================================


async def get_verified_mcp_user_id():

    access_token = get_access_token()

    if access_token is None:

        raise MCPAuthenticationError(
            "Authenticated MCP access is required."
        )

    if access_token.resource != MCP_RESOURCE_URL:

        raise MCPAuthenticationError(
            "Invalid MCP token resource."
        )

    payload = await asyncio.to_thread(
        authenticate_mcp_token,
        access_token.token
    )

    if payload is None:

        raise MCPAuthenticationError(
            "MCP authentication is no longer valid."
        )

    return payload["sub"]
