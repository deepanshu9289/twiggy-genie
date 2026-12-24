from app.personalized_delivery import (
    enrich_personalized_recommendations,
)
import math
import re
import sqlite3

from app.search_engine import search_food

from app.recommendation import recommend_food

from app.profile_service import (
    get_customer_profile_with_address,
)

from app.profile_validation import (
    normalize_preferred_city,
    normalize_preferred_budget,
    normalize_diet,
    normalize_allergens,
    normalize_disliked_ingredients,
    normalize_jain_preference,
    normalize_spice_preference,
    normalize_min_rating,
    normalize_preferred_platform,
    validate_dietary_compatibility,
)

from app.food_safety import (
    check_allergen_conflicts,
    check_jain_compatibility,
    check_spice_compatibility,
)


ALLOWED_REQUEST_FIELDS = frozenset({

    "query",
    "city",
    "budget",
    "diet",
    "allergens",
    "disliked_ingredients",
    "jain_only",
    "max_spice",
    "min_rating",
    "preferred_platform",
    "limit",

})


class PersonalizationDataError(RuntimeError):

    pass


# ==========================================
# REQUEST VALIDATION
# ==========================================


def validate_personalization_request(request):

    if not isinstance(request, dict):

        raise ValueError(
            "Recommendation request must be a dictionary."
        )

    unknown_fields = (
        set(request) - ALLOWED_REQUEST_FIELDS
    )

    if unknown_fields:

        raise ValueError(
            "Unsupported recommendation fields."
        )

    query = request.get("query", "")

    if not isinstance(query, str):

        raise ValueError(
            "Search query must be a string."
        )

    if len(query) > 200:

        raise ValueError(
            "Search query cannot exceed 200 characters."
        )

    if any(
        not character.isprintable()
        for character in query
    ):

        raise ValueError(
            "Search query contains invalid characters."
        )

    limit = request.get("limit", 5)

    if type(limit) is not int or not 1 <= limit <= 50:

        raise ValueError(
            "Recommendation limit must be an integer "
            "between 1 and 50."
        )

    return {
        "query": " ".join(query.strip().split()),
        "limit": limit,
    }


# ==========================================
# RESOLVE CUSTOMER PREFERENCES
# ==========================================


def resolve_personalized_preferences(
    context,
    request
):

    validated = validate_personalization_request(
        request
    )

    profile = context["profile"]

    requested_city = normalize_preferred_city(
        request.get("city")
    )

    if context["has_default_address"]:

        city = context["effective_city"]

        city_source = "default_address"

        if requested_city and requested_city != city:

            raise ValueError(
                "Requested city conflicts with the "
                "default delivery address."
            )

        city_supported = context[
            "delivery_city_supported"
        ]

    else:

        city = (
            requested_city
            or profile["preferred_city"]
        )

        if requested_city:

            city_source = "request"

        elif city:

            city_source = "preferred_city"

        else:

            city_source = "none"

        city_supported = bool(city)

    # Use the stricter available budget.

    saved_budget = profile["preferred_budget"]

    requested_budget = normalize_preferred_budget(
        request.get("budget")
    )

    budgets = [

        budget

        for budget in (
            saved_budget,
            requested_budget
        )

        if budget is not None

    ]

    effective_budget = (
        min(budgets)
        if budgets
        else None
    )

    # Preserve saved dietary restrictions.

    saved_diet = profile["diet"]

    requested_diet = normalize_diet(
        request.get("diet", "")
    )

    if (
        saved_diet
        and requested_diet
        and saved_diet != requested_diet
    ):

        raise ValueError(
            "Requested diet conflicts with the "
            "saved dietary preference."
        )

    effective_diet = (
        saved_diet or requested_diet
    )

    # Existing allergy restrictions cannot be removed
    # through a recommendation request.

    requested_allergens = normalize_allergens(
        request.get("allergens", [])
    )

    effective_allergens = sorted(
        set(profile["allergens"])
        | set(requested_allergens)
    )

    # Merge disliked ingredient preferences.

    requested_dislikes = normalize_disliked_ingredients(
        request.get("disliked_ingredients", [])
    )

    effective_dislikes = (
        normalize_disliked_ingredients(
            sorted(
                set(profile["disliked_ingredients"])
                | set(requested_dislikes)
            )
        )
    )

    # Jain preference can be strengthened but
    # cannot be silently disabled.

    requested_jain = normalize_jain_preference(
        request.get("jain_only", False)
    )

    effective_jain = (
        profile["jain_only"]
        or requested_jain
    )

    compatibility = validate_dietary_compatibility(
        effective_diet,
        effective_jain
    )

    # Apply stricter spice and rating preferences.

    requested_spice = normalize_spice_preference(
        request.get("max_spice", 5)
    )

    effective_spice = min(
        profile["max_spice"],
        requested_spice
    )

    requested_rating = normalize_min_rating(
        request.get("min_rating", 0)
    )

    effective_rating = max(
        profile["min_rating"],
        requested_rating
    )

    # Platform preference remains informational.

    if "preferred_platform" in request:

        platform = normalize_preferred_platform(
            request["preferred_platform"]
        )

    else:

        platform = profile["preferred_platform"]

    return {

        "query": validated["query"],

        "limit": validated["limit"],

        "city": city,

        "city_source": city_source,

        "delivery_city_supported": city_supported,

        "budget": effective_budget,

        "diet": compatibility["diet"],

        "allergens": effective_allergens,

        "disliked_ingredients": effective_dislikes,

        "jain_only": compatibility["jain_only"],

        "max_spice": effective_spice,

        "min_rating": effective_rating,

        "preferred_platform": platform,

    }


# ==========================================
# DISLIKED INGREDIENT NAME SCREENING
# ==========================================


def normalize_matching_text(value):

    return " ".join(
        re.findall(
            r"[^\W_]+",
            value.casefold()
        )
    )


def find_disliked_name_matches(
    dish_name,
    disliked_ingredients
):

    normalized_name = (
        " "
        + normalize_matching_text(dish_name)
        + " "
    )

    matches = []

    for ingredient in disliked_ingredients:

        normalized_ingredient = (
            normalize_matching_text(ingredient)
        )

        if not normalized_ingredient:

            continue

        phrase = (
            " "
            + normalized_ingredient
            + " "
        )

        plural_phrase = (
            " "
            + normalized_ingredient
            + "s "
        )

        if (
            phrase in normalized_name
            or plural_phrase in normalized_name
        ):

            matches.append(ingredient)

    return sorted(set(matches))


# ==========================================
# DISH DATA VALIDATION
# ==========================================


def valid_number(value, minimum, maximum=None):

    if type(value) not in (int, float):

        return False

    if not math.isfinite(value):

        return False

    if value < minimum:

        return False

    if maximum is not None and value > maximum:

        return False

    return True


def evaluate_personalized_dish(
    food,
    preferences
):

    if not isinstance(food, dict):

        return None, "invalid_dish_data"

    if not isinstance(
        food.get("dish_name"),
        str
    ) or not food["dish_name"].strip():

        return None, "invalid_dish_data"

    if not isinstance(
        food.get("dish_id"),
        str
    ) or not food["dish_id"]:

        return None, "invalid_dish_data"

    if food.get("diet") not in (
        "veg",
        "nonveg",
        "egg"
    ):

        return None, "invalid_diet_data"

    numeric_validation = (

        valid_number(
            food.get("price"),
            0
        ),

        valid_number(
            food.get("rating"),
            0,
            5
        ),

        valid_number(
            food.get("restaurant_rating"),
            0,
            5
        ),

        valid_number(
            food.get("prep_minutes"),
            0
        ),

    )

    if not all(numeric_validation):

        return None, "invalid_dish_data"

    if food.get("city") != preferences["city"]:

        return None, "city_mismatch"

    if food["price"] > preferences["budget"]:

        return None, "over_budget"

    if food["rating"] < preferences["min_rating"]:

        return None, "below_minimum_rating"

    if (
        preferences["diet"]
        and food["diet"] != preferences["diet"]
    ):

        return None, "diet_mismatch"

    # Use the existing allergen safety service.

    allergy_check = check_allergen_conflicts(
        preferences["allergens"],
        food.get("allergens")
    )

    if not allergy_check["allowed"]:

        return None, "allergen_conflict_or_unverified"

    # Use the existing Jain compatibility service.

    jain_check = check_jain_compatibility(
        preferences["jain_only"],
        food["diet"],
        food.get("jain_friendly")
    )

    if not jain_check["allowed"]:

        return None, "jain_incompatible"

    # Use the existing spice compatibility service.

    spice_check = check_spice_compatibility(
        preferences["max_spice"],
        food.get("spice_level")
    )

    if not spice_check["allowed"]:

        return None, "spice_incompatible"

    # Dataset does not provide a full ingredient list.

    disliked_matches = find_disliked_name_matches(
        food["dish_name"],
        preferences["disliked_ingredients"]
    )

    if disliked_matches:

        return None, "disliked_ingredient_name_match"

    candidate = food.copy()

    candidate["safety_checks"] = {

        "allergens": allergy_check,

        "jain": jain_check,

        "spice": spice_check,

        "disliked_ingredients": {

            "status": (
                "name_screened_ingredients_unverified"
                if preferences["disliked_ingredients"]
                else "no_restriction"
            ),

            "matched_names": [],

            "complete_ingredients_verified": False,

        },

    }

    return candidate, None


# ==========================================
# GENERATE PERSONALIZED RECOMMENDATIONS
# ==========================================


def get_personalized_recommendations(
    user_id,
    request
):

    validate_personalization_request(request)

    context = get_customer_profile_with_address(
        user_id
    )

    preferences = resolve_personalized_preferences(
        context,
        request
    )

    result = {

        "status": "success",

        "preferences": preferences,

        "required_fields": [],

        "total_candidates": 0,

        "total_eligible": 0,

        "total_recommendations": 0,

        "excluded_reasons": {},

        "recommendations": [],

        "data_source": "Twiggy Commerce dataset",

        "price_scope": "dish_price_only",

        "preferred_platform": (
            preferences["preferred_platform"]
        ),

        "external_platform_data_available": False,

        "order_placed": False,

        "ingredient_information": (
            "Dish-name screening only. Full ingredients "
            "and cross-contamination are not verified."
        ),

    }

    if (
        context["has_default_address"]
        and not preferences["delivery_city_supported"]
    ):

        result["status"] = "unsupported_delivery_city"

        result["required_fields"] = [
            "default_address"
        ]

        return enrich_personalized_recommendations(
            context,
            result
        )

    if not preferences["city"]:

        result["required_fields"].append(
            "city"
        )

    if preferences["budget"] is None:

        result["required_fields"].append(
            "budget"
        )

    if result["required_fields"]:

        result["status"] = "needs_input"

        return enrich_personalized_recommendations(
            context,
            result
        )

    # Existing search excludes closed restaurants.

    try:

        candidates = search_food(

            query=preferences["query"],

            city=preferences["city"],

            max_price=preferences["budget"],

            diet=preferences["diet"],

            allergens=preferences["allergens"],

            min_rating=preferences["min_rating"],

            jain_only=preferences["jain_only"],

            max_spice=preferences["max_spice"],

            sort_by="rating",

        )

    except (
        sqlite3.Error,
        ValueError,
        TypeError,
        AttributeError,
    ) as error:

        raise PersonalizationDataError(
            "Recommendation data is unavailable or invalid."
        ) from error

    result["total_candidates"] = len(candidates)

    eligible = []

    excluded_reasons = {}

    for food in candidates:

        candidate, reason = evaluate_personalized_dish(
            food,
            preferences
        )

        if reason:

            excluded_reasons[reason] = (
                excluded_reasons.get(reason, 0)
                + 1
            )

            continue

        eligible.append(candidate)

    result["total_eligible"] = len(eligible)

    result["excluded_reasons"] = excluded_reasons

    # Preserve the original scoring algorithm.

    recommendations = recommend_food(
        eligible,
        preferences["budget"],
        preferences["limit"]
    )

    result["recommendations"] = recommendations

    result["total_recommendations"] = len(
        recommendations
    )

    if not recommendations:

        result["status"] = "no_matches"

    return enrich_personalized_recommendations(
        context,
        result
    )
