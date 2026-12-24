from app.profile_validation import (
    normalize_allergens,
    normalize_jain_preference,
    normalize_spice_preference
)


# Check dish allergens against customer allergies

def check_allergen_conflicts(
    customer_allergens,
    dish_allergens
):

    customer_allergens = normalize_allergens(
        customer_allergens
    )


    # No declared customer allergies

    if not customer_allergens:

        return {
            "status": "no_restriction",
            "allowed": True,
            "conflicting_allergens": [],
            "message": "No customer allergies declared."
        }


    # Missing or invalid dish allergen information

    if not isinstance(dish_allergens, list):

        return {
            "status": "unverified",
            "allowed": False,
            "conflicting_allergens": [],
            "message": (
                "Dish allergen information is "
                "missing or invalid."
            )
        }


    # Empty allergen information

    if not dish_allergens:

        return {
            "status": "unverified",
            "allowed": False,
            "conflicting_allergens": [],
            "message": (
                "No allergens are listed. "
                "Allergen absence cannot be verified."
            )
        }


    # Normalize recorded dish allergens

    try:

        dish_allergens = normalize_allergens(
            dish_allergens
        )

    except ValueError:

        return {
            "status": "unverified",
            "allowed": False,
            "conflicting_allergens": [],
            "message": (
                "Dish contains unsupported or "
                "invalid allergen information."
            )
        }


    # Identify matching allergens

    conflicts = sorted(
        set(customer_allergens)
        & set(dish_allergens)
    )


    # Reject dishes containing declared allergens

    if conflicts:

        return {
            "status": "conflict",
            "allowed": False,
            "conflicting_allergens": conflicts,
            "message": (
                "Dish contains recorded allergens "
                "that conflict with customer allergies."
            )
        }


    # No recorded allergen conflict

    return {
        "status": "no_recorded_conflict",
        "allowed": True,
        "conflicting_allergens": [],
        "message": (
            "No recorded allergen conflict found. "
            "Ingredients and cross-contamination "
            "must be confirmed with the restaurant."
        )
    }

# Check whether a dish satisfies Jain preferences

def check_jain_compatibility(
    jain_only,
    dish_diet,
    dish_jain_friendly
):

    jain_only = normalize_jain_preference(
        jain_only
    )


    # No Jain-only restriction

    if not jain_only:

        return {
            "status": "no_restriction",
            "allowed": True,
            "message": (
                "Jain-only preference is disabled."
            )
        }


    # Validate recorded dietary information

    if not isinstance(dish_diet, str):

        return {
            "status": "unverified",
            "allowed": False,
            "message": (
                "Dish dietary information is "
                "missing or invalid."
            )
        }


    if dish_diet not in ("veg", "nonveg", "egg"):

        return {
            "status": "unverified",
            "allowed": False,
            "message": (
                "Dish dietary classification "
                "is invalid."
            )
        }


    # Reject non-vegetarian and egg dishes

    if dish_diet != "veg":

        return {
            "status": "incompatible_diet",
            "allowed": False,
            "message": (
                "Jain-only preference requires "
                "vegetarian food."
            )
        }


    # Validate Jain-friendly information

    if not isinstance(dish_jain_friendly, bool):

        return {
            "status": "unverified",
            "allowed": False,
            "message": (
                "Dish Jain-friendly information "
                "is missing or invalid."
            )
        }


    # Reject non-Jain-friendly dishes

    if not dish_jain_friendly:

        return {
            "status": "not_jain_friendly",
            "allowed": False,
            "message": (
                "Dish is not marked as Jain-friendly."
            )
        }


    # Dish satisfies recorded Jain requirements

    return {
        "status": "jain_compatible",
        "allowed": True,
        "message": (
            "Dish is vegetarian and marked as "
            "Jain-friendly in the dataset. "
            "Confirm ingredients and preparation "
            "with the restaurant if required."
        )
    }

# Check whether a dish satisfies spice preferences

def check_spice_compatibility(
    max_spice,
    dish_spice_level
):

    # Normalize customer spice preference

    max_spice = normalize_spice_preference(
        max_spice
    )


    # Validate recorded dish spice information

    if type(dish_spice_level) is not int:

        return {
            "status": "unverified",
            "allowed": False,
            "max_spice": max_spice,
            "dish_spice_level": None,
            "message": (
                "Dish spice information is "
                "missing or invalid."
            )
        }


    # Validate recorded spice level range

    if not 0 <= dish_spice_level <= 5:

        return {
            "status": "unverified",
            "allowed": False,
            "max_spice": max_spice,
            "dish_spice_level": dish_spice_level,
            "message": (
                "Dish spice level is outside "
                "the supported range of 0 to 5."
            )
        }


    # Reject dishes exceeding customer preference

    if dish_spice_level > max_spice:

        return {
            "status": "too_spicy",
            "allowed": False,
            "max_spice": max_spice,
            "dish_spice_level": dish_spice_level,
            "message": (
                "Dish exceeds the customer's "
                "maximum spice preference."
            )
        }


    # Dish satisfies customer spice preference

    return {
        "status": "spice_compatible",
        "allowed": True,
        "max_spice": max_spice,
        "dish_spice_level": dish_spice_level,
        "message": (
            "Recorded dish spice level is within "
            "the customer's preferred limit."
        )
    }