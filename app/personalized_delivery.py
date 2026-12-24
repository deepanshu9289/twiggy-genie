
import math
import sqlite3

from app.delivery_service import (
    estimate_delivery,
    validate_coordinates,
)

from app.profile_service import (
    get_customer_profile_with_address,
)


class CustomerDeliveryDataError(RuntimeError):

    pass


# ==========================================
# DISH IDENTIFIER VALIDATION
# ==========================================


def normalize_delivery_dish_id(dish_id):

    if not isinstance(dish_id, str):

        raise ValueError(
            "Dish identifier must be a string."
        )

    if len(dish_id) > 100:

        raise ValueError(
            "Dish identifier is too long."
        )

    if any(
        not character.isprintable()
        for character in dish_id
    ):

        raise ValueError(
            "Dish identifier contains invalid characters."
        )

    normalized = dish_id.strip().upper()

    if not normalized:

        raise ValueError(
            "Dish identifier cannot be empty."
        )

    return normalized


# ==========================================
# RESOLVE DEFAULT DELIVERY LOCATION
# ==========================================


def resolve_default_delivery_location(context):

    default_address = context.get(
        "default_address"
    )

    if (
        not context.get("has_default_address")
        or default_address is None
    ):

        return {

            "status": "address_required",

            "available": False,

            "message": (
                "Add a default delivery address "
                "to calculate the delivery ETA."
            ),

        }

    if not context.get(
        "delivery_city_supported"
    ):

        return {

            "status": "unsupported_delivery_city",

            "available": False,

            "message": (
                "The default address city is not "
                "supported for delivery."
            ),

        }

    latitude = default_address.get(
        "latitude"
    )

    longitude = default_address.get(
        "longitude"
    )

    if (
        type(latitude) not in (int, float)
        or type(longitude) not in (int, float)
    ):

        return {

            "status": "coordinates_required",

            "available": False,

            "message": (
                "Valid coordinates are required "
                "for the default delivery address."
            ),

        }

    try:

        validate_coordinates(
            latitude,
            longitude
        )

    except ValueError:

        return {

            "status": "invalid_coordinates",

            "available": False,

            "message": (
                "The saved address coordinates "
                "are invalid."
            ),

        }

    return {

        "status": "available",

        "available": True,

        "city": default_address["city"],

        "latitude": latitude,

        "longitude": longitude,

    }


# ==========================================
# VERIFY EXISTING ETA RESULT
# ==========================================


def verify_delivery_estimate(
    estimate,
    dish_id
):

    if not isinstance(estimate, dict):

        raise CustomerDeliveryDataError(
            "Invalid delivery estimate response."
        )

    if estimate.get("dish_id") != dish_id:

        raise CustomerDeliveryDataError(
            "Delivery dish identity mismatch."
        )

    required_numeric_fields = (

        "distance_km",

        "estimated_road_km",

        "prep_minutes",

        "travel_minutes",

        "eta_minutes",

    )

    for field in required_numeric_fields:

        value = estimate.get(field)

        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or value < 0
        ):

            raise CustomerDeliveryDataError(
                f"Invalid delivery estimate field: {field}"
            )

    expected_eta = (

        estimate["prep_minutes"]

        + estimate["travel_minutes"]

    )

    if not math.isclose(
        estimate["eta_minutes"],
        expected_eta
    ):

        raise CustomerDeliveryDataError(
            "Delivery ETA calculation is inconsistent."
        )

    if (
        estimate.get("estimate_type") != "approximate"
        or estimate.get("live_traffic") is not False
    ):

        raise CustomerDeliveryDataError(
            "Unexpected delivery estimation metadata."
        )

    return estimate


# ==========================================
# ESTIMATE DELIVERY USING EXISTING CONTEXT
# ==========================================


def estimate_delivery_for_context(
    context,
    dish_id
):

    normalized_dish_id = normalize_delivery_dish_id(
        dish_id
    )

    location = resolve_default_delivery_location(
        context
    )

    if not location["available"]:

        return {

            "status": location["status"],

            "message": location["message"],

            "delivery_estimate": None,

            "order_placed": False,

        }

    try:

        estimate = estimate_delivery(

            normalized_dish_id,

            location["latitude"],

            location["longitude"]

        )

    except (
        sqlite3.Error,
        ValueError,
        TypeError,
        OverflowError,
    ) as error:

        raise CustomerDeliveryDataError(
            "Delivery estimate could not be calculated."
        ) from error

    if not isinstance(estimate, dict):

        raise CustomerDeliveryDataError(
            "Invalid delivery service response."
        )

    if "error" in estimate:

        if estimate["error"] == "Dish not found":

            return {

                "status": "dish_not_found",

                "message": "Requested dish not found.",

                "delivery_estimate": None,

                "order_placed": False,

            }

        if estimate["error"] == "Restaurant is closed":

            return {

                "status": "restaurant_closed",

                "message": (
                    "Restaurant is currently marked closed."
                ),

                "delivery_estimate": None,

                "order_placed": False,

            }

        raise CustomerDeliveryDataError(
            "Unexpected delivery service error."
        )

    if estimate.get("city") != location["city"]:

        return {

            "status": "cross_city_delivery_not_supported",

            "message": (
                "Restaurant and delivery address "
                "must be in the same supported city."
            ),

            "delivery_estimate": None,

            "order_placed": False,

        }

    verified_estimate = verify_delivery_estimate(

        estimate,

        normalized_dish_id

    )

    return {

        "status": "available",

        "message": (
            "Approximate delivery estimate based "
            "on preparation time and estimated road distance."
        ),

        "delivery_estimate": verified_estimate,

        "order_placed": False,

    }


# ==========================================
# AUTHENTICATED CUSTOMER DELIVERY ESTIMATE
# ==========================================


def get_customer_delivery_estimate(
    user_id,
    dish_id
):

    normalized_dish_id = normalize_delivery_dish_id(
        dish_id
    )

    context = get_customer_profile_with_address(
        user_id
    )

    return estimate_delivery_for_context(

        context,

        normalized_dish_id

    )


# ==========================================
# ADD ETA TO PERSONALIZED RECOMMENDATIONS
# ==========================================


def enrich_personalized_recommendations(
    context,
    recommendation_result
):

    result = recommendation_result.copy()

    location = resolve_default_delivery_location(
        context
    )

    original_recommendations = result.get(
        "recommendations",
        []
    )

    enriched_recommendations = []

    unavailable_candidates = {}

    available_estimates = 0

    for food in original_recommendations:

        item = food.copy()

        try:

            delivery = estimate_delivery_for_context(

                context,

                item["dish_id"]

            )

        except CustomerDeliveryDataError:

            delivery = {

                "status": "estimate_unavailable",

                "delivery_estimate": None,

            }

        status = delivery["status"]

        # Do not retain a recommendation that has
        # become unavailable or is in another city.

        if status in (

            "restaurant_closed",

            "dish_not_found",

            "cross_city_delivery_not_supported",

        ):

            unavailable_candidates[status] = (

                unavailable_candidates.get(status, 0)

                + 1

            )

            continue

        item["delivery_eta_status"] = status

        item["delivery_estimate"] = delivery.get(
            "delivery_estimate"
        )

        if status == "available":

            available_estimates += 1

        enriched_recommendations.append(
            item
        )

    result["recommendations"] = (
        enriched_recommendations
    )

    result["total_recommendations"] = len(
        enriched_recommendations
    )

    result["delivery_estimates_available"] = (
        available_estimates
    )

    result["delivery_excluded_reasons"] = (
        unavailable_candidates
    )

    result["delivery_estimate_type"] = (
        "approximate"
    )

    result["live_traffic"] = False

    if not location["available"]:

        result["delivery_eta_status"] = (
            location["status"]
        )

    elif not enriched_recommendations:

        result["delivery_eta_status"] = (
            "no_recommendations"
        )

    elif available_estimates == len(
        enriched_recommendations
    ):

        result["delivery_eta_status"] = (
            "available"
        )

    elif available_estimates == 0:

        result["delivery_eta_status"] = (
            "estimate_unavailable"
        )

    else:

        result["delivery_eta_status"] = (
            "partial"
        )

    if (
        result["status"] == "success"
        and not enriched_recommendations
    ):

        result["status"] = "no_matches"

    return result
