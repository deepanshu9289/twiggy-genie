
from typing import Any, Optional

from fastapi import (
    APIRouter,
    Body,
    Depends,
    HTTPException,
    Response,
)

from pydantic import BaseModel

from app.auth_dependency import get_current_user

import app.profile_service as profile_service
import app.address_service as address_service


# ==========================================
# RESPONSE MODELS
# ==========================================


class CustomerProfileResponse(BaseModel):

    user_id: str

    preferred_city: str

    diet: str

    allergens: list[str]

    disliked_ingredients: list[str]

    jain_only: bool

    max_spice: int

    preferred_budget: Optional[float]

    min_rating: float

    preferred_platform: str

    created_at: str

    updated_at: str


# ==========================================
# SECURITY HELPERS
# ==========================================


def prevent_private_response_caching(
    response: Response
):

    response.headers["Cache-Control"] = "no-store"

    response.headers["Pragma"] = "no-cache"


def get_authenticated_customer_id(
    current_user: dict = Depends(get_current_user)
):

    user_id = current_user.get("id")

    if not isinstance(user_id, str) or not user_id.strip():

        raise HTTPException(
            status_code=401,
            detail="Invalid customer identity.",
            headers={
                "WWW-Authenticate": "Bearer"
            }
        )

    return user_id


def validate_request_object(payload):

    if not isinstance(payload, dict):

        raise HTTPException(
            status_code=422,
            detail="Request body must be a JSON object."
        )

    if any(
        field in payload
        for field in (
            "id",
            "user_id",
            "password",
            "password_hash",
            "access_token",
            "refresh_token",
            "role",
            "is_active",
        )
    ):

        raise HTTPException(
            status_code=422,
            detail="Protected fields cannot be modified."
        )

    return payload


# ==========================================
# SERVICE ERROR HANDLING
# ==========================================


def execute_customer_service(
    operation,
    *arguments
):

    try:

        return operation(*arguments)

    except (
        profile_service.InvalidProfileCustomerError,
        profile_service.ProfileCustomerNotFoundError,
        profile_service.InactiveProfileCustomerError,
        address_service.CustomerNotFoundError,
        address_service.InactiveCustomerError,
    ) as error:

        raise HTTPException(
            status_code=401,
            detail="Customer authentication is no longer valid.",
            headers={
                "WWW-Authenticate": "Bearer"
            }
        ) from error

    except (
        profile_service.CustomerProfileNotFoundError,
        address_service.AddressNotFoundError,
    ) as error:

        raise HTTPException(
            status_code=404,
            detail="Requested customer resource not found."
        ) from error

    except (
        profile_service.ProfileResetConfirmationError,
    ) as error:

        raise HTTPException(
            status_code=400,
            detail="Explicit reset confirmation is required."
        ) from error

    except (
        profile_service.ProfileDatabaseError,
        address_service.AddressDatabaseError,
    ) as error:

        raise HTTPException(
            status_code=503,
            detail="Customer service temporarily unavailable."
        ) from error

    except profile_service.ProfileDataIntegrityError as error:

        raise HTTPException(
            status_code=500,
            detail="Customer data integrity verification failed."
        ) from error

    except ValueError as error:

        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error


# ==========================================
# PROFILE ROUTER
# ==========================================


profile_router = APIRouter(

    prefix="/profile",

    dependencies=[
        Depends(prevent_private_response_caching)
    ],

)


# ==========================================
# GET CUSTOMER PROFILE
# ==========================================


@profile_router.get(
    "",
    response_model=CustomerProfileResponse,
    tags=["Customer Profile"]
)
def read_customer_profile(

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_customer_service(
        profile_service.get_customer_profile,
        user_id
    )


# ==========================================
# COMPLETE PROFILE UPDATE
# ==========================================


@profile_router.put(
    "",
    response_model=CustomerProfileResponse,
    tags=["Customer Profile"]
)
def replace_customer_profile(

    payload: Any = Body(...),

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    preferences = validate_request_object(
        payload
    )

    return execute_customer_service(
        profile_service.update_customer_profile,
        user_id,
        preferences
    )


# ==========================================
# PARTIAL PROFILE UPDATE
# ==========================================


@profile_router.patch(
    "",
    response_model=CustomerProfileResponse,
    tags=["Customer Profile"]
)
def modify_customer_profile(

    payload: Any = Body(...),

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    preferences = validate_request_object(
        payload
    )

    return execute_customer_service(
        profile_service.update_customer_profile_partial,
        user_id,
        preferences
    )


# ==========================================
# RESET CUSTOMER PROFILE
# ==========================================


@profile_router.post(
    "/reset",
    response_model=CustomerProfileResponse,
    tags=["Customer Profile"]
)
def restore_customer_profile(

    payload: Any = Body(...),

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    request = validate_request_object(
        payload
    )

    if set(request) != {"confirm"}:

        raise HTTPException(
            status_code=422,
            detail="Only the confirm field is permitted."
        )

    if request["confirm"] is not True:

        raise HTTPException(
            status_code=400,
            detail="Explicit reset confirmation is required."
        )

    return execute_customer_service(
        profile_service.reset_customer_profile,
        user_id,
        True
    )


# ==========================================
# COMPLETE CUSTOMER CONTEXT
# ==========================================


@profile_router.get(
    "/context",
    tags=["Customer Profile"]
)
def read_customer_context(

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_customer_service(
        profile_service.get_customer_profile_with_address,
        user_id
    )


# ==========================================
# GET ALL CUSTOMER ADDRESSES
# ==========================================


@profile_router.get(
    "/addresses",
    tags=["Delivery Addresses"]
)
def read_customer_addresses(

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_customer_service(
        address_service.get_addresses,
        user_id
    )


# ==========================================
# CREATE CUSTOMER ADDRESS
# ==========================================


@profile_router.post(
    "/addresses",
    status_code=201,
    tags=["Delivery Addresses"]
)
def create_customer_address(

    payload: Any = Body(...),

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    address = validate_request_object(
        payload
    )

    return execute_customer_service(
        address_service.add_address,
        user_id,
        address
    )


# ==========================================
# GET DEFAULT CUSTOMER ADDRESS
# ==========================================


@profile_router.get(
    "/addresses/default",
    tags=["Delivery Addresses"]
)
def read_default_customer_address(

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    address = execute_customer_service(
        address_service.get_default_address,
        user_id
    )

    return {
        "default_address": address
    }


# ==========================================
# GET SINGLE CUSTOMER ADDRESS
# ==========================================


@profile_router.get(
    "/addresses/{address_id}",
    tags=["Delivery Addresses"]
)
def read_customer_address(

    address_id: str,

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_customer_service(
        address_service.get_address_by_id,
        user_id,
        address_id
    )


# ==========================================
# UPDATE CUSTOMER ADDRESS
# ==========================================


@profile_router.patch(
    "/addresses/{address_id}",
    tags=["Delivery Addresses"]
)
def modify_customer_address(

    address_id: str,

    payload: Any = Body(...),

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    updates = validate_request_object(
        payload
    )

    return execute_customer_service(
        address_service.update_address,
        user_id,
        address_id,
        updates
    )


# ==========================================
# SET DEFAULT DELIVERY ADDRESS
# ==========================================


@profile_router.patch(
    "/addresses/{address_id}/default",
    tags=["Delivery Addresses"]
)
def change_default_customer_address(

    address_id: str,

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_customer_service(
        address_service.set_default_address,
        user_id,
        address_id
    )


# ==========================================
# DELETE CUSTOMER ADDRESS
# ==========================================


@profile_router.delete(
    "/addresses/{address_id}",
    tags=["Delivery Addresses"]
)
def remove_customer_address(

    address_id: str,

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_customer_service(
        address_service.delete_address,
        user_id,
        address_id
    )
