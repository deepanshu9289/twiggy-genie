
import json
import math

from typing import Literal

from pydantic import BaseModel, Field

from app.agent_language import suggest_catalog_query

from app.transaction_manager import (
    database_transaction
)

from app.cart_service import (
    get_cart_customer_context,
    validate_cart_dish,
    decode_dish_allergens,
    validate_dish_id
)

from app.profile_validation import (
    normalize_allergens
)

from app.address_validation import (
    SUPPORTED_DELIVERY_CITIES
)

from app.delivery_service import (
    calculate_distance,
    ROAD_DISTANCE_FACTOR,
    AVERAGE_SPEED_KMPH
)


# ==========================================
# CATALOGUE EXCEPTIONS
# ==========================================


class CatalogError(ValueError):
    pass


class CatalogRestaurantNotFoundError(CatalogError):
    pass


# ==========================================
# SEARCH FILTER MODELS
# ==========================================


from app.meal_categories import matches_meal_kind

class CatalogFilters(BaseModel):

    meal_kind: Literal["", "dessert", "main", "light", "snack", "breakfast"] = ""

    query: str = Field(
        default="",
        max_length=200
    )

    city: str = Field(
        default="",
        max_length=100
    )

    cuisine: str = Field(
        default="",
        max_length=100
    )

    diet: Literal[
        "",
        "veg",
        "nonveg",
        "egg",
        "jain"
    ] = ""

    allergens: list[str] = Field(
        default_factory=list
    )

    jain_only: bool = False

    max_price: float | None = Field(
        default=None,
        gt=0,
        allow_inf_nan=False
    )

    min_rating: float = Field(
        default=0,
        ge=0,
        le=5
    )

    max_spice: int = Field(
        default=5,
        ge=0,
        le=5
    )

    min_spice: int = Field(default=0, ge=0, le=5)

    max_eta_minutes: int | None = Field(
        default=None,
        ge=1,
        le=1440
    )

    sort_by: Literal[
        "rating",
        "price",
        "fastest"
    ] = "rating"

    limit: int = Field(
        default=10,
        ge=1,
        le=100
    )


# ==========================================
# TYPED MCP OUTPUT MODELS
# ==========================================


class CatalogDish(BaseModel):

    dish_id: str

    dish_name: str

    price: int

    rating: float

    diet: str

    allergens: list[str]

    jain_friendly: bool

    spice_level: int

    prep_minutes: int

    eta_minutes: int | None


class CatalogRestaurant(BaseModel):

    restaurant_id: str

    name: str

    city: str

    cuisine: list[str]

    rating: float

    is_open: bool

    matching_dishes: int = 0

    minimum_price: int | None = None

    minimum_eta_minutes: int | None = None

    dishes: list[CatalogDish] = Field(
        default_factory=list
    )


class RestaurantSearchResult(BaseModel):

    status: str

    city: str

    total_restaurants: int = 0

    total_matching_dishes: int = 0

    restaurants: list[CatalogRestaurant] = Field(
        default_factory=list
    )

    message: str = ""

    estimate_type: str = "approximate"

    live_traffic: bool = False


class RestaurantMenuResult(BaseModel):

    status: str

    restaurant: CatalogRestaurant

    total_matching_dishes: int

    message: str = ""

    estimate_type: str = "approximate"

    live_traffic: bool = False


# ==========================================
# CATALOGUE UTILITIES
# ==========================================


def normalize_catalog_text(value):

    return " ".join(
        value.casefold().split()
    )


def normalize_catalog_city(city):

    normalized = normalize_catalog_text(
        city
    )

    if not normalized:

        return ""

    for supported_city in SUPPORTED_DELIVERY_CITIES:

        if normalize_catalog_text(
            supported_city
        ) == normalized:

            return supported_city

    raise CatalogError(
        "Unsupported delivery city."
    )


def decode_cuisine(value):

    try:

        result = json.loads(value)

    except (
        ValueError,
        TypeError,
        RecursionError
    ):

        return []

    if not isinstance(result, list):

        return []

    return [
        item.strip()

        for item in result

        if isinstance(item, str)
        and item.strip()
    ]


# ==========================================
# MERGE CUSTOMER AND SEARCH CONSTRAINTS
# ==========================================



def resolve_catalog_context(
    context,
    filters
):

    profile = dict(
        context["profile"]
    )

    effective_context = dict(context)

    requested_city = normalize_catalog_city(
        filters.city
    )

    current_city = context["effective_city"]

    if (
        requested_city
        and current_city
        and requested_city.casefold()
        != current_city.casefold()
    ):

        raise CatalogError(
            "Requested city conflicts with your "
            "customer delivery city."
        )

    city = current_city or requested_city

    if city:

        city = normalize_catalog_city(city)

    effective_context["effective_city"] = city

    effective_context[
        "delivery_city_supported"
    ] = bool(city)

    # Merge saved dietary restrictions with
    # additional search restrictions.

    allowed_diets = set(
        context.get(
            "allowed_diets",
            [profile["diet"]]
            if profile["diet"]
            else []
        )
    )

    requested_diet = filters.diet

    jain_requested = (
        filters.jain_only
        or requested_diet == "jain"
    )

    if requested_diet == "jain":

        requested_diet = "veg"

    if requested_diet:

        if (
            allowed_diets
            and requested_diet not in allowed_diets
        ):

            raise CatalogError(
                "Requested diet conflicts with "
                "your saved dietary preference."
            )

        allowed_diets = {
            requested_diet
        }

    effective_jain = (
        profile["jain_only"]
        or jain_requested
    )

    if effective_jain:

        if (
            allowed_diets
            and "veg" not in allowed_diets
        ):

            raise CatalogError(
                "Jain food requires vegetarian dishes."
            )

        allowed_diets = {"veg"}

    effective_context["allowed_diets"] = sorted(
        allowed_diets
    )

    if len(allowed_diets) == 1:

        profile["diet"] = next(
            iter(allowed_diets)
        )

    profile["jain_only"] = effective_jain

    profile["allergens"] = normalize_allergens(
        profile["allergens"]
        + filters.allergens
    )

    profile["max_spice"] = min(
        profile["max_spice"],
        filters.max_spice
    )

    profile["min_rating"] = max(
        profile["min_rating"],
        filters.min_rating
    )

    budgets = [

        budget

        for budget in (
            profile["preferred_budget"],
            filters.max_price
        )

        if budget is not None
    ]

    profile["preferred_budget"] = (
        min(budgets)
        if budgets
        else None
    )

    effective_context["profile"] = profile

    return effective_context



# ==========================================
# DELIVERY ETA
# ==========================================


def calculate_catalog_eta(
    row,
    context
):

    if not context["eta_available"]:

        return None

    address = context["default_address"]

    if address is None:

        return None

    coordinates = (
        row["lat"],
        row["lng"],
        address["latitude"],
        address["longitude"]
    )

    if any(
        type(value) not in (int, float)
        or not math.isfinite(value)

        for value in coordinates
    ):

        return None

    try:

        distance = calculate_distance(
            *coordinates
        )

    except ValueError:

        return None

    travel_minutes = math.ceil(
        distance
        * ROAD_DISTANCE_FACTOR
        / AVERAGE_SPEED_KMPH
        * 60
    )

    return (
        row["prep_minutes"]
        + travel_minutes
    )


# ==========================================
# CATALOGUE DATABASE QUERY
# ==========================================


def get_catalog_rows(
    conn,
    city,
    restaurant_id=None
):

    sql = """
        SELECT

            r.id AS restaurant_id,

            r.name AS restaurant,

            r.city,

            r.cuisine,

            r.rating AS restaurant_rating,

            r.is_open,

            r.lat,

            r.lng,

            d.id AS dish_id,

            d.name AS dish_name,

            d.price,

            d.rating,

            d.veg_type AS diet,

            d.allergens,

            d.jain_friendly,

            d.spice_level,

            d.prep_minutes

        FROM restaurants AS r

        JOIN dishes AS d
            ON d.restaurant_id = r.id

        WHERE r.is_open = 1
    """

    parameters = []

    if city:

        sql += " AND lower(r.city) = lower(?)"

        parameters.append(city)

    if restaurant_id is not None:

        sql += " AND r.id = ?"

        parameters.append(
            restaurant_id
        )

    sql += " ORDER BY r.id, d.id"

    return conn.execute(
        sql,
        parameters
    ).fetchall()


# ==========================================
# GROUP SAFE MATCHING DISHES
# ==========================================


def build_catalog_matches(
    rows,
    context,
    filters
):

    restaurants = {}

    requested_query = normalize_catalog_text(
        filters.query
    )

    requested_cuisine = normalize_catalog_text(
        filters.cuisine
    )

    for row in rows:

        cuisines = decode_cuisine(
            row["cuisine"]
        )

        normalized_cuisines = [
            normalize_catalog_text(cuisine)
            for cuisine in cuisines
        ]

        if (
            requested_cuisine
            and not any(
                requested_cuisine in cuisine
                for cuisine in normalized_cuisines
            )
        ):

            continue

        searchable_text = normalize_catalog_text(
            " ".join([
                row["restaurant"],
                row["dish_name"],
                *cuisines
            ])
        )

        if (
            requested_query
            and requested_query not in searchable_text
        ):

            continue

        if not matches_meal_kind(row["dish_name"], filters.meal_kind):
            continue

        if type(row["spice_level"]) is not int or row["spice_level"] < filters.min_spice:
            continue

        # Reuse the existing cart safety rules.
        # Never weaken saved customer preferences.

        if validate_cart_dish(
            row,
            context
        ):

            continue

        budget = context[
            "profile"
        ]["preferred_budget"]

        if budget is not None and row["price"] > budget:

            continue

        restaurant_rating = row[
            "restaurant_rating"
        ]

        if (
            type(restaurant_rating) not in (int, float)
            or not math.isfinite(restaurant_rating)
            or not 0 <= restaurant_rating <= 5
            or restaurant_rating < filters.min_rating
        ):

            continue

        if (
            type(row["prep_minutes"]) is not int
            or row["prep_minutes"] < 0
        ):

            continue

        eta = calculate_catalog_eta(
            row,
            context
        )

        if filters.max_eta_minutes is not None:

            if (
                eta is None
                or eta > filters.max_eta_minutes
            ):

                continue

        allergens = decode_dish_allergens(
            row["allergens"]
        )

        if allergens is None:

            continue

        dish = CatalogDish(
            dish_id=row["dish_id"],

            dish_name=row["dish_name"],

            price=row["price"],

            rating=row["rating"],

            diet=row["diet"],

            allergens=allergens,

            jain_friendly=bool(
                row["jain_friendly"]
            ),

            spice_level=row["spice_level"],

            prep_minutes=row["prep_minutes"],

            eta_minutes=eta
        )

        restaurant_id = row["restaurant_id"]

        if restaurant_id not in restaurants:

            restaurants[restaurant_id] = (
                CatalogRestaurant(
                    restaurant_id=restaurant_id,

                    name=row["restaurant"],

                    city=row["city"],

                    cuisine=cuisines,

                    rating=restaurant_rating,

                    is_open=True
                )
            )

        restaurants[
            restaurant_id
        ].dishes.append(dish)

    for restaurant in restaurants.values():

        restaurant.matching_dishes = len(
            restaurant.dishes
        )

        restaurant.minimum_price = min(
            dish.price
            for dish in restaurant.dishes
        )

        etas = [
            dish.eta_minutes

            for dish in restaurant.dishes

            if dish.eta_minutes is not None
        ]

        restaurant.minimum_eta_minutes = (
            min(etas)
            if etas
            else None
        )

        if filters.sort_by == "price":

            restaurant.dishes.sort(
                key=lambda dish: (
                    dish.price,
                    -dish.rating,
                    dish.dish_id
                )
            )

        elif filters.sort_by == "fastest":

            restaurant.dishes.sort(
                key=lambda dish: (
                    dish.eta_minutes is None,

                    dish.eta_minutes
                    if dish.eta_minutes is not None
                    else dish.prep_minutes,

                    -dish.rating,
                    dish.dish_id
                )
            )

        else:

            restaurant.dishes.sort(
                key=lambda dish: (
                    -dish.rating,
                    dish.price,
                    dish.dish_id
                )
            )

    return list(restaurants.values())


# ==========================================
# SEARCH RESTAURANTS
# ==========================================


def catalog_matches_with_correction(rows, context, filters):
    """Only retry a unique spelling correction; all original filters remain."""
    matches = build_catalog_matches(rows, context, filters)
    if matches or not filters.query:
        return matches, None
    labels = [label for row in rows for label in (
        row["dish_name"], row["restaurant"], *decode_cuisine(row["cuisine"])
    )]
    corrected = suggest_catalog_query(filters.query, labels)
    if corrected is None:
        return matches, None
    matches = build_catalog_matches(
        rows, context, filters.model_copy(update={"query": corrected})
    )
    return matches, corrected if matches else None


def search_catalog(
    user_id,
    filters
):

    with database_transaction(
        write=True
    ) as conn:

        context = get_cart_customer_context(
            conn,
            user_id
        )

        context = resolve_catalog_context(
            context,
            filters
        )

        city = context["effective_city"]

        if not city:

            return RestaurantSearchResult(
                status="requires_city",
                city="",
                message=(
                    "Please specify your delivery city."
                )
            )

        if (
            filters.max_eta_minutes is not None
            and not context["eta_available"]
        ):

            return RestaurantSearchResult(
                status="requires_address",

                city=city,

                message=(
                    "A delivery address is required "
                    "to verify delivery ETA."
                )
            )

        rows = get_catalog_rows(
            conn,
            city
        )

        restaurants, corrected_query = catalog_matches_with_correction(
            rows,
            context,
            filters
        )

        total_restaurants = len(
            restaurants
        )

        total_dishes = sum(
            restaurant.matching_dishes
            for restaurant in restaurants
        )

        if filters.sort_by == "price":

            restaurants.sort(
                key=lambda restaurant: (
                    restaurant.minimum_price,
                    -restaurant.rating,
                    restaurant.restaurant_id
                )
            )

        elif filters.sort_by == "fastest":

            restaurants.sort(
                key=lambda restaurant: (
                    restaurant.minimum_eta_minutes is None,

                    restaurant.minimum_eta_minutes
                    if restaurant.minimum_eta_minutes is not None
                    else min(
                        dish.prep_minutes
                        for dish in restaurant.dishes
                    ),

                    -restaurant.rating
                )
            )

        else:

            restaurants.sort(
                key=lambda restaurant: (
                    -restaurant.rating,
                    restaurant.minimum_price,
                    restaurant.restaurant_id
                )
            )

        selected = restaurants[:filters.limit]

        # Return a compact restaurant preview.
        # Full matching menus use get_menu.

        for restaurant in selected:

            restaurant.dishes = (
                restaurant.dishes[:5]
            )

        return RestaurantSearchResult(
            status=(
                "ok"
                if selected
                else "no_matches"
            ),

            city=city,

            total_restaurants=total_restaurants,

            total_matching_dishes=total_dishes,

            restaurants=selected,

            message=(
                ("Matching restaurants found. Interpreted dish search as: " + corrected_query + "."
                 if corrected_query else "Matching restaurants found.")
                if selected
                else "No matching safe dishes found."
            )
        )


# ==========================================
# GET RESTAURANT MENU
# ==========================================


def get_catalog_menu(
    user_id,
    restaurant_id,
    filters
):

    restaurant_id = validate_dish_id(
        restaurant_id
    )

    with database_transaction(
        write=True
    ) as conn:

        context = get_cart_customer_context(
            conn,
            user_id
        )

        row = conn.execute(
            """
            SELECT
                id,
                name,
                city,
                cuisine,
                rating,
                is_open

            FROM restaurants

            WHERE id = ?
            """,
            (restaurant_id,)
        ).fetchone()

        if row is None:

            raise CatalogRestaurantNotFoundError(
                "Restaurant not found."
            )

        restaurant = CatalogRestaurant(
            restaurant_id=row["id"],
            name=row["name"],
            city=row["city"],
            cuisine=decode_cuisine(
                row["cuisine"]
            ),
            rating=row["rating"],
            is_open=row["is_open"] == 1
        )

        if not restaurant.is_open:

            return RestaurantMenuResult(
                status="restaurant_closed",

                restaurant=restaurant,

                total_matching_dishes=0,

                message=(
                    "Restaurant is currently closed."
                )
            )

        effective_filters = filters.model_copy(
            update={
                "city": row["city"]
            }
        )

        context = resolve_catalog_context(
            context,
            effective_filters
        )

        if (
            filters.max_eta_minutes is not None
            and not context["eta_available"]
        ):

            return RestaurantMenuResult(
                status="requires_address",

                restaurant=restaurant,

                total_matching_dishes=0,

                message=(
                    "A delivery address is required "
                    "to verify delivery ETA."
                )
            )

        rows = get_catalog_rows(
            conn,
            row["city"],
            restaurant_id
        )

        matches, corrected_query = catalog_matches_with_correction(
            rows,
            context,
            effective_filters
        )

        if not matches:

            return RestaurantMenuResult(
                status="no_matches",

                restaurant=restaurant,

                total_matching_dishes=0,

                message="No matching safe dishes found."
            )

        restaurant = matches[0]

        total_matches = restaurant.matching_dishes

        restaurant.dishes = (
            restaurant.dishes[:filters.limit]
        )

        return RestaurantMenuResult(
            status="ok",

            restaurant=restaurant,

            total_matching_dishes=total_matches,

            message=("Matching menu retrieved. Interpreted dish search as: " + corrected_query + "."
                     if corrected_query else "Matching menu retrieved.")
        )
