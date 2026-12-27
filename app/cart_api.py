
import sqlite3
from functools import partial
import math

from typing import Optional, Annotated


from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query
)

from pydantic import BaseModel, Field

from app.profile_api import (
    get_authenticated_customer_id,
    prevent_private_response_caching
)

from app.profile_service import (
    InvalidProfileCustomerError,
    ProfileCustomerNotFoundError,
    InactiveProfileCustomerError,
    ProfileDatabaseError,
    ProfileDataIntegrityError
)

from app.cart_service import (
    view_cart,
    add_to_cart,
    update_cart_quantity,
    remove_from_cart,
    clear_cart,
    CartValidationError,
    CartItemNotFoundError,
    CartConflictError
)


# ==========================================
# REQUEST MODELS
# ==========================================



DishID = Annotated[
    str,
    Field(
        strict=True,
        min_length=1,
        max_length=128
    )
]

CartQuantity = Annotated[
    int,
    Field(
        strict=True,
        ge=1,
        le=99
    )
]



class CartRequestModel(BaseModel):

    class Config:
        extra = "forbid"


class AddCartItemRequest(CartRequestModel):

    dish_id: DishID

    quantity: CartQuantity = 1


class UpdateCartQuantityRequest(CartRequestModel):

    quantity: CartQuantity


# ==========================================
# RESPONSE MODELS
# ==========================================


class CartIssueResponse(BaseModel):

    dish_id: Optional[str] = None

    message: str


class CartItemResponse(BaseModel):

    dish_id: str

    dish_name: Optional[str]

    restaurant_id: Optional[str]

    restaurant: Optional[str]

    city: Optional[str]

    quantity: int

    unit_price: Optional[int]

    line_total: Optional[int]

    rating: Optional[float]

    diet: Optional[str]

    allergens: Optional[list[str]]

    spice_level: Optional[int]

    prep_minutes: Optional[int]

    is_valid: bool

    issues: list[str]


class CartResponse(BaseModel):

    user_id: str

    revision: int

    updated_at: Optional[str]

    items: list[CartItemResponse]

    total_items: int

    total_quantity: int

    subtotal: Optional[int]

    currency: str

    pricing_scope: str

    preferred_budget: Optional[float]

    effective_city: str

    is_empty: bool

    is_valid: bool

    issues: list[CartIssueResponse]

    requires_additional_confirmation: bool


# ==========================================
# RESPONSE SAFETY
# ==========================================


def sanitize_cart_response(snapshot):

    for item in snapshot["items"]:

        price = item["unit_price"]

        if type(price) is not int or price < 0:

            item["unit_price"] = None

        rating = item["rating"]

        if (
            type(rating) not in (int, float)
            or not math.isfinite(rating)
            or not 0 <= rating <= 5
        ):

            item["rating"] = None

        for field in (
            "spice_level",
            "prep_minutes"
        ):

            value = item[field]

            if type(value) is not int or value < 0:

                item[field] = None

    return snapshot


# ==========================================
# ERROR HANDLING
# ==========================================


def cart_http_error(
    status_code,
    detail,
    authentication_error=False
):

    headers = {
        "Cache-Control": "no-store",
        "Pragma": "no-cache"
    }

    if authentication_error:

        headers["WWW-Authenticate"] = "Bearer"

    return HTTPException(
        status_code=status_code,
        detail=detail,
        headers=headers
    )


def execute_cart_operation(
    operation,
    *arguments
):

    try:

        result = operation(*arguments)

        return sanitize_cart_response(result)

    except (
        InvalidProfileCustomerError,
        ProfileCustomerNotFoundError,
        InactiveProfileCustomerError
    ) as error:

        raise cart_http_error(
            401,
            "Customer authentication is no longer valid.",
            authentication_error=True
        ) from error

    except CartItemNotFoundError as error:

        raise cart_http_error(
            404,
            str(error)
        ) from error

    except CartValidationError as error:

        raise cart_http_error(
            422,
            str(error)
        ) from error

    except CartConflictError as error:

        raise cart_http_error(
            409,
            str(error)
        ) from error

    except ProfileDataIntegrityError as error:

        raise cart_http_error(
            500,
            "Customer data integrity verification failed."
        ) from error

    except (
        ProfileDatabaseError,
        sqlite3.Error
    ) as error:

        raise cart_http_error(
            503,
            "Cart service temporarily unavailable."
        ) from error


# ==========================================
# CART ROUTER
# ==========================================


cart_router = APIRouter(

    prefix="/cart",

    tags=["Shopping Cart"],

    dependencies=[
        Depends(prevent_private_response_caching)
    ]
)


# ==========================================
# VIEW CART
# ==========================================


@cart_router.get(
    "",
    response_model=CartResponse
)
def view_cart_endpoint(

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_cart_operation(
        view_cart,
        user_id
    )


# ==========================================
# ADD TO CART
# ==========================================


@cart_router.post(
    "/items",
    response_model=CartResponse
)
def add_cart_item_endpoint(

    request: AddCartItemRequest,

    user_id: str = Depends(
        get_authenticated_customer_id
    ),

    expected_revision: Annotated[Optional[int], Query(ge=0, le=9007199254740991)] = None
):

    return execute_cart_operation(
        add_to_cart if expected_revision is None else partial(add_to_cart, expected_revision=expected_revision),
        user_id,
        request.dish_id,
        request.quantity
    )


# ==========================================
# UPDATE QUANTITY
# ==========================================


@cart_router.patch(
    "/items/{dish_id}",
    response_model=CartResponse
)
def update_cart_item_endpoint(

    dish_id: str,

    request: UpdateCartQuantityRequest,

    user_id: str = Depends(
        get_authenticated_customer_id
    ),

    expected_revision: Annotated[Optional[int], Query(ge=0, le=9007199254740991)] = None
):

    return execute_cart_operation(
        update_cart_quantity if expected_revision is None else partial(update_cart_quantity, expected_revision=expected_revision),
        user_id,
        dish_id,
        request.quantity
    )


# ==========================================
# REMOVE ITEM
# ==========================================


@cart_router.delete(
    "/items/{dish_id}",
    response_model=CartResponse
)
def remove_cart_item_endpoint(

    dish_id: str,

    user_id: str = Depends(
        get_authenticated_customer_id
    ),

    expected_revision: Annotated[Optional[int], Query(ge=0, le=9007199254740991)] = None
):

    return execute_cart_operation(
        remove_from_cart if expected_revision is None else partial(remove_from_cart, expected_revision=expected_revision),
        user_id,
        dish_id
    )


# ==========================================
# CLEAR CART
# ==========================================


@cart_router.delete(
    "",
    response_model=CartResponse
)
def clear_cart_endpoint(

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_cart_operation(
        clear_cart,
        user_id
    )
