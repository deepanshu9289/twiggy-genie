
import sqlite3

from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    Query
)

from pydantic import (
    BaseModel,
    Field,
    StrictBool
)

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

from app.cart_api import cart_http_error

from app.cart_service import CartConflictError

from app.order_service import (
    preview_order,
    place_order,
    OrderPreviewError,
    OrderConfirmationError,
    OrderConfirmationNotFoundError,
    OrderDataIntegrityError
)

from app.order_tracking import (
    track_order,
    get_order_history,
    cancel_order,
    OrderNotFoundError,
    OrderCancellationError,
    OrderTrackingValidationError
)


# ==========================================
# ORDER ROUTER
# ==========================================


order_router = APIRouter(

    prefix="/orders",

    tags=["Orders"],

    dependencies=[
        Depends(prevent_private_response_caching)
    ]
)


# ==========================================
# ORDER REQUEST MODELS
# ==========================================


class PlaceOrderRequest(BaseModel):

    confirmation_id: Annotated[
        str,
        Field(
            strict=True,
            min_length=1,
            max_length=128
        )
    ]

    confirm: StrictBool

    class Config:

        extra = "forbid"


# ==========================================
# ORDER ERROR HANDLING
# ==========================================


def execute_order_operation(
    operation,
    *arguments
):

    try:

        return operation(*arguments)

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

    except (
        OrderConfirmationNotFoundError,
        OrderNotFoundError
    ) as error:

        raise cart_http_error(
            404,
            str(error)
        ) from error

    except (
        OrderPreviewError,
        OrderConfirmationError,
        CartConflictError,
        OrderCancellationError
    ) as error:

        raise cart_http_error(
            409,
            str(error)
        ) from error

    except OrderTrackingValidationError as error:

        raise cart_http_error(
            422,
            str(error)
        ) from error

    except (
        OrderDataIntegrityError,
        ProfileDataIntegrityError
    ) as error:

        raise cart_http_error(
            500,
            "Order data integrity verification failed."
        ) from error

    except (
        sqlite3.Error,
        ProfileDatabaseError
    ) as error:

        raise cart_http_error(
            503,
            "Order service temporarily unavailable."
        ) from error


# ==========================================
# PREVIEW ORDER
# ==========================================


@order_router.post("/preview")
def preview_order_endpoint(

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_order_operation(
        preview_order,
        user_id
    )


# ==========================================
# PLACE ORDER
# ==========================================


@order_router.post("/place")
def place_order_endpoint(

    request: PlaceOrderRequest,

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_order_operation(
        place_order,
        user_id,
        request.confirmation_id,
        request.confirm
    )


# ==========================================
# CUSTOMER ORDER HISTORY
# ==========================================


@order_router.get("")
def order_history_endpoint(

    limit: int = Query(
        default=20,
        ge=1,
        le=100
    ),

    offset: int = Query(
        default=0,
        ge=0
    ),

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_order_operation(
        get_order_history,
        user_id,
        limit,
        offset
    )


# ==========================================
# TRACK SINGLE ORDER
# ==========================================


@order_router.get("/{order_id}")
def track_order_endpoint(

    order_id: str,

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_order_operation(
        track_order,
        user_id,
        order_id
    )


# ==========================================
# CANCEL ORDER
# ==========================================


@order_router.post("/{order_id}/cancel")
def cancel_order_endpoint(

    order_id: str,

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    return execute_order_operation(
        cancel_order,
        user_id,
        order_id
    )


# Authenticated server-pushed simulated order status feed for the chat UI.
from fastapi import Request
from fastapi.responses import StreamingResponse
from app.auth_dependency import oauth2_scheme
from app.order_live import iter_order_updates


@order_router.get("/live/stream", response_class=StreamingResponse)
async def live_order_stream_endpoint(
    request: Request,
    user_id: str = Depends(get_authenticated_customer_id),
    token: str = Depends(oauth2_scheme)
):
    return StreamingResponse(
        iter_order_updates(user_id, token, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store, no-transform",
            "Pragma": "no-cache",
            "X-Accel-Buffering": "no",
            "X-Content-Type-Options": "nosniff",
        }
    )
