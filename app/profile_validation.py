import re

from decimal import Decimal, InvalidOperation

from app.address_validation import (
    normalize_city,
    SUPPORTED_DELIVERY_CITIES,
)


# ==========================================================
# DIETARY PREFERENCES
# ==========================================================

DIET_ALIASES = {
    "": "",
    "any": "",
    "all": "",
    "no preference": "",
    "unrestricted": "",
    "veg": "veg",
    "vegetarian": "veg",
    "pure veg": "veg",
    "pure vegetarian": "veg",
    "nonveg": "nonveg",
    "non veg": "nonveg",
    "non-veg": "nonveg",
    "non vegetarian": "nonveg",
    "non-vegetarian": "nonveg",
    "nonvegetarian": "nonveg",
    "egg": "egg",
    "eggetarian": "egg"
}


def normalize_diet(diet):

    if not isinstance(diet, str):

        raise ValueError(
            "Dietary preference must be a string."
        )

    normalized_diet = " ".join(
        diet.strip().lower().split()
    )

    if normalized_diet not in DIET_ALIASES:

        raise ValueError(
            "Invalid dietary preference. "
            "Choose veg, nonveg, egg or any."
        )

    return DIET_ALIASES[normalized_diet]


# ==========================================================
# ALLERGEN PREFERENCES
# ==========================================================

SUPPORTED_ALLERGENS = {
    "dairy",
    "egg",
    "gluten",
    "peanut",
    "shellfish",
    "soy",
    "tree_nut"
}


ALLERGEN_ALIASES = {

    # Dairy

    "dairy": "dairy",
    "milk": "dairy",
    "cheese": "dairy",
    "butter": "dairy",
    "cream": "dairy",
    "paneer": "dairy",
    "whey": "dairy",
    "casein": "dairy",
    "curd": "dairy",
    "yogurt": "dairy",
    "ghee": "dairy",

    # Egg

    "egg": "egg",
    "eggs": "egg",
    "egg white": "egg",
    "egg yolk": "egg",

    # Gluten

    "gluten": "gluten",
    "wheat": "gluten",
    "barley": "gluten",
    "rye": "gluten",

    # Peanut

    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "moongfali": "peanut",

    # Shellfish

    "shellfish": "shellfish",
    "shrimp": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "oyster": "shellfish",

    # Soy

    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "soy bean": "soy",
    "tofu": "soy",

    # Tree nuts

    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
    "hazelnut": "tree_nut",
    "hazelnuts": "tree_nut"
}


def normalize_allergen(allergen):

    if not isinstance(allergen, str):

        raise ValueError(
            "Allergen must be a string."
        )

    normalized = " ".join(
        allergen.strip()
        .lower()
        .replace("_", " ")
        .replace("-", " ")
        .split()
    )

    if not normalized:

        raise ValueError(
            "Allergen cannot be empty."
        )

    if normalized not in ALLERGEN_ALIASES:

        raise ValueError(
            f"Unsupported allergen: {allergen}. "
            "The dataset cannot reliably filter "
            "this allergen."
        )

    return ALLERGEN_ALIASES[normalized]


def normalize_allergens(allergens):

    if isinstance(allergens, str):

        if not allergens.strip():

            return []

        allergens = allergens.split(",")


    if not isinstance(allergens, list):

        raise ValueError(
            "Allergens must be a list "
            "or comma-separated string."
        )


    normalized_allergens = set()


    for allergen in allergens:

        normalized = normalize_allergen(allergen)

        normalized_allergens.add(normalized)


    return sorted(normalized_allergens)


# ==========================================================
# DISLIKED INGREDIENTS
# ==========================================================

def normalize_disliked_ingredients(ingredients):

    # Accept comma-separated ingredient strings

    if isinstance(ingredients, str):

        # Reject control and invisible characters

        if any(
            not character.isprintable()
            for character in ingredients
        ):

            raise ValueError(
                "Disliked ingredients contain "
                "invalid characters."
            )


        if not ingredients.strip():

            return []

        ingredients = ingredients.split(",")


    # Validate input data type

    if not isinstance(ingredients, list):

        raise ValueError(
            "Disliked ingredients must be a list "
            "or comma-separated string."
        )


    # Limit maximum number of ingredients

    if len(ingredients) > 50:

        raise ValueError(
            "Maximum 50 disliked ingredients allowed."
        )


    normalized_ingredients = set()


    for ingredient in ingredients:

        # Validate individual ingredient type

        if not isinstance(ingredient, str):

            raise ValueError(
                "Each ingredient must be a string."
            )


        # Reject control and invisible characters

        if any(
            not character.isprintable()
            for character in ingredient
        ):

            raise ValueError(
                "Ingredient name contains "
                "invalid characters."
            )


        # Normalize ingredient name

        normalized = " ".join(
            ingredient.strip().lower().split()
        )


        # Reject empty ingredient names

        if not normalized:

            raise ValueError(
                "Ingredient name cannot be empty."
            )


        # Validate maximum ingredient length

        if len(normalized) > 100:

            raise ValueError(
                "Ingredient name cannot exceed "
                "100 characters."
            )


        # Require alphabetic characters

        if not any(
            character.isalpha()
            for character in normalized
        ):

            raise ValueError(
                "Ingredient name must contain letters."
            )


        # Remove duplicate ingredients

        normalized_ingredients.add(normalized)


    return sorted(normalized_ingredients)


# ==========================================================
# JAIN FOOD PREFERENCES
# ==========================================================

JAIN_TRUE_VALUES = {
    "true",
    "yes",
    "y",
    "1",
    "jain",
    "jain only",
    "jain food",
    "enabled",
    "on"
}


JAIN_FALSE_VALUES = {
    "false",
    "no",
    "n",
    "0",
    "",
    "non jain",
    "any",
    "no preference",
    "disabled",
    "off"
}



def normalize_jain_preference(jain_only):

    """
    Normalize and validate Jain dietary preferences.

    Accept explicit Boolean values and supported
    string aliases.

    Reject empty, unsupported and invalid inputs.
    """

    # Accept Boolean values.

    if isinstance(jain_only, bool):

        return jain_only

    # Reject unsupported data types.

    if not isinstance(jain_only, str):

        raise ValueError(
            "Jain preference must be a boolean "
            "or supported string."
        )

    # Reject invalid control characters.

    if any(
        not character.isprintable()
        for character in jain_only
    ):

        raise ValueError(
            "Jain preference contains invalid characters."
        )

    # Normalize capitalization and separators.

    normalized = " ".join(
        jain_only.strip()
        .lower()
        .replace("-", " ")
        .replace("_", " ")
        .split()
    )

    # Reject empty values.

    if not normalized:

        raise ValueError(
            "Jain preference cannot be empty."
        )

    # Enable Jain-only preference.

    if normalized in JAIN_TRUE_VALUES:

        return True

    # Disable Jain-only preference.

    if normalized in JAIN_FALSE_VALUES:

        return False

    # Reject unsupported preference values.

    raise ValueError(
        "Invalid Jain preference. "
        "Choose yes or no."
    )


def validate_dietary_compatibility(diet, jain_only):

    normalized_diet = normalize_diet(diet)

    normalized_jain = normalize_jain_preference(
        jain_only
    )


    # Reject incompatible dietary preferences

    if normalized_jain:

        if normalized_diet in ("nonveg", "egg"):

            raise ValueError(
                "Jain-only preference is incompatible "
                "with non-vegetarian or egg diets."
            )


        # Jain food must be vegetarian

        normalized_diet = "veg"


    return {
        "diet": normalized_diet,
        "jain_only": normalized_jain
    }


# ==========================================================
# SPICE PREFERENCES
# ==========================================================

SPICE_ALIASES = {

    # Level 0: No spice

    "0": 0,
    "no spice": 0,
    "non spicy": 0,
    "not spicy": 0,
    "zero spice": 0,
    "no chilli": 0,
    "no chili": 0,
    "without spice": 0,
    "bilkul teekha nahi": 0,

    # Level 1: Very mild

    "1": 1,
    "very mild": 1,
    "very low": 1,
    "low spice": 1,
    "less spicy": 1,
    "little spicy": 1,
    "kam teekha": 1,
    "low": 1,

    # Level 2: Mild

    "2": 2,
    "mild": 2,
    "mild spice": 2,
    "mildly spicy": 2,
    "slightly spicy": 2,
    "halka teekha": 2,

    # Level 3: Medium

    "3": 3,
    "medium": 3,
    "medium spice": 3,
    "medium spicy": 3,
    "moderate": 3,
    "moderately spicy": 3,

    # Level 4: Hot

    "4": 4,
    "hot": 4,
    "spicy": 4,
    "high spice": 4,
    "high": 4,
    "teekha": 4,

    # Level 5: Very hot

    "5": 5,
    "very hot": 5,
    "very spicy": 5,
    "extra spicy": 5,
    "extremely spicy": 5,
    "maximum spice": 5,
    "bahut teekha": 5,
    "any": 5,
    "all": 5,
    "no preference": 5,
    "unrestricted": 5
}


def normalize_spice_preference(spice):

    # Accept valid integer spice levels

    if type(spice) is int:

        if 0 <= spice <= 5:

            return spice

        raise ValueError(
            "Spice level must be between 0 and 5."
        )


    # Reject unsupported data types

    if not isinstance(spice, str):

        raise ValueError(
            "Spice preference must be an integer "
            "or supported string."
        )


    # Reject control characters

    if any(
        not character.isprintable()
        for character in spice
    ):

        raise ValueError(
            "Spice preference contains "
            "invalid characters."
        )


    # Remove surrounding whitespace

    spice = spice.strip().lower()


    # Accept only exact numeric spice strings

    if spice in ("0", "1", "2", "3", "4", "5"):

        return int(spice)


    # Reject malformed numeric values

    if any(
        character.isnumeric()
        for character in spice
    ):

        raise ValueError(
            "Invalid numeric spice preference."
        )


    # Normalize descriptive spice aliases

    normalized_spice = " ".join(
        spice.replace("-", " ")
        .replace("_", " ")
        .split()
    )


    # Check supported spice aliases

    if normalized_spice not in SPICE_ALIASES:

        raise ValueError(
            "Invalid spice preference. "
            "Choose a spice level from 0 to 5 "
            "or a supported spice description."
        )


    return SPICE_ALIASES[normalized_spice]


def validate_max_spice(
    saved_max_spice=5,
    requested_max_spice=None
):

    # Normalize saved customer preference

    saved_limit = normalize_spice_preference(
        saved_max_spice
    )


    # Use saved preference if no request exists

    if requested_max_spice is None:

        return {
            "saved_max_spice": saved_limit,
            "requested_max_spice": None,
            "effective_max_spice": saved_limit,
            "override_required": False
        }


    # Normalize current request

    requested_limit = normalize_spice_preference(
        requested_max_spice
    )


    # Apply stricter spice preference

    effective_limit = min(
        saved_limit,
        requested_limit
    )


    # Detect requests exceeding saved preferences

    override_required = (
        requested_limit > saved_limit
    )


    return {
        "saved_max_spice": saved_limit,
        "requested_max_spice": requested_limit,
        "effective_max_spice": effective_limit,
        "override_required": override_required
    }


# ==========================================================
# PREFERRED CITY
# ==========================================================

def normalize_preferred_city(city):
    """
    Normalize and validate the customer's preferred city.

    An empty string represents no saved city preference.
    Only cities supported by the restaurant dataset
    can be selected as preferred cities.
    """

    if city is None:

        return ""


    if not isinstance(city, str):

        raise ValueError(
            "Preferred city must be a string."
        )


    if not city.strip():

        return ""


    normalized_city = normalize_city(city)


    if normalized_city not in SUPPORTED_DELIVERY_CITIES:

        supported_cities = ", ".join(
            sorted(SUPPORTED_DELIVERY_CITIES)
        )

        raise ValueError(
            "Preferred city is not supported. "
            f"Supported cities: {supported_cities}."
        )


    return normalized_city


# ==========================================================
# PREFERRED BUDGET
# ==========================================================

MIN_PREFERRED_BUDGET = Decimal("0.01")

MAX_PREFERRED_BUDGET = Decimal("1000000.00")

BUDGET_DECIMAL_PRECISION = Decimal("0.01")


def normalize_preferred_budget(budget):
    """
    Normalize and validate a preferred budget in INR.

    None represents no saved budget preference.

    Valid budgets are positive, finite amounts
    with a maximum of two decimal places.
    """

    if budget is None:

        return None


    if type(budget) not in (int, float, str):

        raise ValueError(
            "Preferred budget must be a number or string."
        )


    if isinstance(budget, str):

        value = budget.strip()

        if not value:

            return None


        # Validate supported INR currency formats

        pattern = (
            r"(?:(?:₹|Rs\.?|INR)\s*)?"
            r"("
            r"(?:[0-9]+"
            r"|[0-9]{1,3}(?:,[0-9]{3})+"
            r"|[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3})"
            r"(?:\.[0-9]{1,2})?"
            r")"
            r"(?:\s*INR)?"
        )

        match = re.fullmatch(
            pattern,
            value,
            flags=re.IGNORECASE
        )

        if match is None:

            raise ValueError(
                "Invalid preferred budget format."
            )


        value = match.group(1).replace(",", "")

    else:

        value = str(budget)


    # Convert to Decimal for accurate validation

    try:

        amount = Decimal(value)

    except InvalidOperation:

        raise ValueError(
            "Invalid preferred budget amount."
        )


    # Reject NaN and infinity

    if not amount.is_finite():

        raise ValueError(
            "Preferred budget must be finite."
        )


    # Validate minimum amount

    if amount < MIN_PREFERRED_BUDGET:

        raise ValueError(
            "Preferred budget must be at least Rs. 0.01."
        )


    # Validate maximum amount

    if amount > MAX_PREFERRED_BUDGET:

        raise ValueError(
            "Preferred budget cannot exceed Rs. 10,00,000."
        )


    # Validate decimal precision

    if amount != amount.quantize(
        BUDGET_DECIMAL_PRECISION
    ):

        raise ValueError(
            "Preferred budget supports a maximum "
            "of two decimal places."
        )


    # Return SQLite-compatible numeric value

    return float(amount)


# ==========================================================
# MINIMUM RATING
# ==========================================================

MIN_PREFERRED_RATING = Decimal("0.00")

MAX_PREFERRED_RATING = Decimal("5.00")

RATING_DECIMAL_PRECISION = Decimal("0.01")


def normalize_min_rating(rating):
    """
    Normalize and validate the customer's minimum rating.

    A rating of 0.0 represents no minimum rating
    preference.

    Valid ratings range from 0 to 5, with a maximum
    of two decimal places.
    """

    if rating is None:

        return 0.0


    if type(rating) not in (int, float, str):

        raise ValueError(
            "Minimum rating must be a number or string."
        )


    if isinstance(rating, str):

        value = rating.strip()

        if not value:

            return 0.0


        # Validate supported rating formats

        pattern = (
            r"([0-9]+(?:\.[0-9]{1,2})?)"
            r"(?:\s*(?:stars?|/5|\+))?"
        )

        match = re.fullmatch(
            pattern,
            value,
            flags=re.IGNORECASE
        )

        if match is None:

            raise ValueError(
                "Invalid minimum rating format."
            )


        value = match.group(1)

    else:

        value = str(rating)


    # Convert rating to Decimal

    try:

        amount = Decimal(value)

    except InvalidOperation:

        raise ValueError(
            "Invalid minimum rating amount."
        )


    # Reject NaN and infinity

    if not amount.is_finite():

        raise ValueError(
            "Minimum rating must be finite."
        )


    # Validate rating range

    if not (
        MIN_PREFERRED_RATING
        <= amount
        <= MAX_PREFERRED_RATING
    ):

        raise ValueError(
            "Minimum rating must be between 0 and 5."
        )


    # Validate decimal precision

    if amount != amount.quantize(
        RATING_DECIMAL_PRECISION
    ):

        raise ValueError(
            "Minimum rating supports a maximum "
            "of two decimal places."
        )


    # Normalize negative zero

    if amount == 0:

        return 0.0


    # Return SQLite-compatible value

    return float(amount)


# ==========================================================
# PREFERRED ORDERING PLATFORM
# ==========================================================

SUPPORTED_ORDERING_PLATFORMS = {

    "twiggy": "Twiggy Commerce",

    "swiggy": "Swiggy",

    "zomato": "Zomato",

    "magicpin": "Magicpin",

}


ORDERING_PLATFORM_ALIASES = {

    "": "",

    "any": "",

    "all": "",

    "none": "",

    "no preference": "",

    "any platform": "",

    "all platforms": "",

    "compare all": "",

    "compare all platforms": "",

    "twiggy": "twiggy",

    "twiggy genie": "twiggy",

    "twiggy commerce": "twiggy",

    "twiggy app": "twiggy",

    "swiggy": "swiggy",

    "swiggy app": "swiggy",

    "zomato": "zomato",

    "zomato app": "zomato",

    "magicpin": "magicpin",

    "magic pin": "magicpin",

    "magicpin app": "magicpin",

}


def normalize_preferred_platform(platform):
    """
    Normalize and validate the customer's preferred
    food ordering platform.

    An empty string represents no saved platform
    preference.

    Saving a preference does not authorize ordering
    or establish an external platform connection.
    """

    if platform is None:

        return ""


    if not isinstance(platform, str):

        raise ValueError(
            "Preferred platform must be a string."
        )


    # Reject excessively long inputs

    if len(platform) > 100:

        raise ValueError(
            "Preferred platform is too long."
        )


    # Reject control characters

    if any(
        not character.isprintable()
        for character in platform
    ):

        raise ValueError(
            "Preferred platform contains invalid characters."
        )


    # Normalize capitalization and whitespace

    normalized_platform = " ".join(
        platform.strip().lower().split()
    )


    # Validate supported platform aliases

    if normalized_platform not in ORDERING_PLATFORM_ALIASES:

        supported_platforms = ", ".join(
            SUPPORTED_ORDERING_PLATFORMS.values()
        )

        raise ValueError(
            "Preferred ordering platform is not supported. "
            f"Supported platforms: {supported_platforms}."
        )


    # Return canonical platform identifier

    return ORDERING_PLATFORM_ALIASES[
        normalized_platform
    ]


def get_platform_display_name(platform):
    """
    Return a customer-friendly ordering platform name.
    """

    normalized_platform = normalize_preferred_platform(
        platform
    )


    if not normalized_platform:

        return "No preference"


    return SUPPORTED_ORDERING_PLATFORMS[
        normalized_platform
    ]


# ==========================================================
# CUSTOMER PROFILE FIELD SECURITY
# ==========================================================

PROFILE_EDITABLE_FIELDS = (

    "preferred_city",

    "diet",

    "allergens",

    "disliked_ingredients",

    "jain_only",

    "max_spice",

    "preferred_budget",

    "min_rating",

    "preferred_platform",

)


ALLOWED_PROFILE_FIELDS = frozenset(
    PROFILE_EDITABLE_FIELDS
)


PROTECTED_PROFILE_FIELDS = frozenset({

    "id",

    "user_id",

    "created_at",

    "updated_at",

    "password_hash",

    "is_active",

    "email",

    "full_name",

    "role",

    "access_token",

    "refresh_token",

})


# ==========================================================
# DEFAULT CUSTOMER PROFILE
# ==========================================================

def get_default_profile_preferences():
    """
    Return a fresh dictionary containing default
    customer profile preferences.
    """

    return {

        "preferred_city": "",

        "diet": "",

        "allergens": [],

        "disliked_ingredients": [],

        "jain_only": False,

        "max_spice": 5,

        "preferred_budget": None,

        "min_rating": 0.0,

        "preferred_platform": "",

    }


# ==========================================================
# PROFILE STRUCTURE VALIDATION
# ==========================================================

def validate_profile_structure(
    profile,
    require_all_fields=False
):
    """
    Validate the structure and allowed fields of
    customer profile input.
    """

    if type(require_all_fields) is not bool:

        raise ValueError(
            "require_all_fields must be a boolean."
        )


    if not isinstance(profile, dict):

        raise ValueError(
            "Customer profile must be a dictionary."
        )


    if any(
        not isinstance(field, str)
        for field in profile
    ):

        raise ValueError(
            "Profile field names must be strings."
        )


    submitted_fields = set(profile)


    # Reject protected fields

    protected_fields = (
        submitted_fields
        & PROTECTED_PROFILE_FIELDS
    )


    if protected_fields:

        raise ValueError(
            "Protected profile fields cannot be modified: "
            + ", ".join(sorted(protected_fields))
        )


    # Reject unknown fields

    unknown_fields = (
        submitted_fields
        - ALLOWED_PROFILE_FIELDS
    )


    if unknown_fields:

        raise ValueError(
            "Unknown profile fields: "
            + ", ".join(sorted(unknown_fields))
        )


    # Check required fields for complete profiles

    if require_all_fields:

        missing_fields = (
            ALLOWED_PROFILE_FIELDS
            - submitted_fields
        )


        if missing_fields:

            raise ValueError(
                "Missing profile fields: "
                + ", ".join(sorted(missing_fields))
            )


    return True


# ==========================================================
# COMPLETE CUSTOMER PROFILE VALIDATION
# ==========================================================

def validate_complete_profile(profile):
    """
    Validate and normalize all customer preferences.

    All nine editable fields must be present.
    """

    validate_profile_structure(
        profile,
        require_all_fields=True
    )


    # Validate diet and Jain compatibility

    dietary_preferences = (
        validate_dietary_compatibility(
            profile["diet"],
            profile["jain_only"]
        )
    )


    # Normalize all profile fields

    normalized_profile = {

        "preferred_city":
            normalize_preferred_city(
                profile["preferred_city"]
            ),

        "diet":
            dietary_preferences["diet"],

        "allergens":
            normalize_allergens(
                profile["allergens"]
            ),

        "disliked_ingredients":
            normalize_disliked_ingredients(
                profile["disliked_ingredients"]
            ),

        "jain_only":
            dietary_preferences["jain_only"],

        "max_spice":
            normalize_spice_preference(
                profile["max_spice"]
            ),

        "preferred_budget":
            normalize_preferred_budget(
                profile["preferred_budget"]
            ),

        "min_rating":
            normalize_min_rating(
                profile["min_rating"]
            ),

        "preferred_platform":
            normalize_preferred_platform(
                profile["preferred_platform"]
            ),

    }


    return normalized_profile


# ==========================================================
# PARTIAL PROFILE UPDATE VALIDATION
# ==========================================================

def validate_profile_update_structure(updates):
    """
    Validate partial customer profile updates.
    """

    validate_profile_structure(
        updates,
        require_all_fields=False
    )


    if not updates:

        raise ValueError(
            "Profile updates cannot be empty."
        )


    return True


# ==========================================================
# MERGE CUSTOMER PROFILE UPDATES
# ==========================================================

def merge_profile_updates(
    existing_profile,
    updates
):
    """
    Merge partial updates into an existing profile.

    Unchanged preferences are preserved.

    The complete merged profile is validated before
    being returned.
    """

    validate_profile_update_structure(
        updates
    )


    # Validate existing profile

    normalized_existing = (
        validate_complete_profile(
            existing_profile
        )
    )


    # Create a separate dictionary

    merged_profile = dict(
        normalized_existing
    )


    # Apply only submitted fields

    merged_profile.update(
        updates
    )


    # Validate complete merged profile

    return validate_complete_profile(
        merged_profile
    )