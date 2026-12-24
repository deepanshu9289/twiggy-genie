
from typing import Any

from fastapi import (
    APIRouter,
    Body,
    Depends,
    HTTPException,
)

from app.profile_api import (
    get_authenticated_customer_id,
    prevent_private_response_caching,
    validate_request_object,
    execute_customer_service,
)

from app.personalization_service import (
    PersonalizationDataError,
    get_personalized_recommendations,
)


personalization_router = APIRouter(

    prefix="/profile",

    tags=["Personalized Recommendations"],

    dependencies=[
        Depends(
            prevent_private_response_caching
        )
    ],

)


@personalization_router.post(
    "/recommendations"
)
def personalized_recommendations_endpoint(

    payload: Any = Body(...),

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    request = validate_request_object(
        payload
    )

    try:

        return execute_customer_service(

            get_personalized_recommendations,

            user_id,

            request

        )

    except PersonalizationDataError as error:

        raise HTTPException(

            status_code=503,

            detail=(
                "Personalized recommendation "
                "data is temporarily unavailable."
            )

        ) from error


# ==========================================
# PERSONALIZED DELIVERY ETA ENDPOINT
# ==========================================

from app.personalized_delivery import (
    CustomerDeliveryDataError,
    get_customer_delivery_estimate,
)


@personalization_router.post(
    "/delivery/estimate",
    tags=["Personalized Delivery"]
)
def personalized_delivery_endpoint(

    payload: Any = Body(...),

    user_id: str = Depends(
        get_authenticated_customer_id
    )

):

    request = validate_request_object(
        payload
    )

    if set(request) != {"dish_id"}:

        raise HTTPException(

            status_code=422,

            detail=(
                "Only the dish_id field is permitted. "
                "Delivery location is retrieved from "
                "the authenticated customer's default address."
            )

        )

    try:

        result = execute_customer_service(

            get_customer_delivery_estimate,

            user_id,

            request["dish_id"]

        )

    except CustomerDeliveryDataError as error:

        raise HTTPException(

            status_code=503,

            detail=(
                "Delivery estimation is "
                "temporarily unavailable."
            )

        ) from error

    if result["status"] == "dish_not_found":

        raise HTTPException(

            status_code=404,

            detail=result["message"]

        )

    if result["status"] != "available":

        raise HTTPException(

            status_code=409,

            detail=result["message"]

        )

    return result
