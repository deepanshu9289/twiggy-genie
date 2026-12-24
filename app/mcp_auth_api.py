
import sqlite3

from fastapi import (
    APIRouter,
    Depends,
    HTTPException
)

from pydantic import BaseModel

from app.profile_api import (
    get_authenticated_customer_id,
    prevent_private_response_caching
)

from app.profile_service import (
    InvalidProfileCustomerError,
    ProfileCustomerNotFoundError,
    InactiveProfileCustomerError,
    ProfileDatabaseError
)

from app.mcp_security import (
    create_mcp_access_token,
    MCP_TOKEN_EXPIRE_MINUTES,
    MCP_RESOURCE_URL
)


# ==========================================
# RESPONSE MODEL
# ==========================================


class MCPTokenResponse(BaseModel):

    token: str

    token_type: str

    expires_in: int

    resource: str


# ==========================================
# MCP AUTHENTICATION ROUTER
# ==========================================


mcp_auth_router = APIRouter(

    prefix="/auth",

    tags=["MCP Authentication"],

    dependencies=[
        Depends(
            prevent_private_response_caching
        )
    ]
)


# ==========================================
# ISSUE AUTHENTICATED MCP TOKEN
# ==========================================


@mcp_auth_router.post(
    "/mcp-token",
    response_model=MCPTokenResponse
)
def issue_mcp_token_endpoint(

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    try:

        token = create_mcp_access_token(
            user_id
        )

        return {
            "token": token,

            "token_type": "bearer",

            "expires_in": (
                MCP_TOKEN_EXPIRE_MINUTES * 60
            ),

            "resource": MCP_RESOURCE_URL
        }

    except (
        InvalidProfileCustomerError,
        ProfileCustomerNotFoundError,
        InactiveProfileCustomerError
    ) as error:

        raise HTTPException(
            status_code=401,

            detail=(
                "Customer authentication "
                "is no longer valid."
            ),

            headers={
                "WWW-Authenticate": "Bearer",
                "Cache-Control": "no-store"
            }
        ) from error

    except (
        sqlite3.Error,
        ProfileDatabaseError
    ) as error:

        raise HTTPException(
            status_code=503,

            detail=(
                "MCP authentication "
                "temporarily unavailable."
            ),

            headers={
                "Cache-Control": "no-store"
            }
        ) from error
