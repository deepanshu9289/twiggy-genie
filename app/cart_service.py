
import json
import math

from app.transaction_manager import database_transaction

from app.profile_service import (
    ensure_customer_profile_row,
    read_customer_context,
    ensure_active_profile_customer
)

from app.food_safety import (
    check_allergen_conflicts,
    check_jain_compatibility,
    check_spice_compatibility
)


MAX_ITEM_QUANTITY = 99


# ==========================================
# CART EXCEPTIONS
# ==========================================


class CartError(ValueError):
    pass


class CartValidationError(CartError):
    pass


class CartItemNotFoundError(CartError):
    pass


class CartConflictError(CartError):
    pass


# ==========================================
# INPUT VALIDATION
# ==========================================


def validate_dish_id(dish_id):

    if not isinstance(dish_id, str):

        raise CartValidationError(
            "Dish ID must be a string."
        )

    dish_id = dish_id.strip()

    if (
        not dish_id
        or len(dish_id) > 128
        or not dish_id.isprintable()
    ):

        raise CartValidationError(
            "Invalid dish ID."
        )

    return dish_id


def validate_quantity(quantity):

    if type(quantity) is not int:

        raise CartValidationError(
            "Quantity must be an integer."
        )

    if not 1 <= quantity <= MAX_ITEM_QUANTITY:

        raise CartValidationError(
            f"Quantity must be between 1 and "
            f"{MAX_ITEM_QUANTITY}."
        )

    return quantity


# ==========================================
# CUSTOMER CONTEXT
# ==========================================



def get_cart_customer_context(conn, user_id):

    user_id = ensure_active_profile_customer(
        conn,
        user_id
    )

    profile_row = ensure_customer_profile_row(
        conn,
        user_id
    )

    context = read_customer_context(
        conn,
        user_id,
        profile_row
    )

    profile_diet = context["profile"]["diet"]

    allowed_diets = (
        [profile_diet]
        if profile_diet
        else []
    )

    if profile_diet == "egg":

        evaluation = conn.execute(
            """
            SELECT diet_mode

            FROM evaluation_customers

            WHERE user_id = ?
            """,
            (user_id,)
        ).fetchone()

        if (
            evaluation is not None
            and evaluation["diet_mode"]
            == "eggetarian"
        ):

            allowed_diets = [
                "veg",
                "egg"
            ]

    context["allowed_diets"] = allowed_diets

    return context



# ==========================================
# DATABASE OPERATIONS
# ==========================================


def ensure_cart_row(conn, user_id):

    conn.execute(
        """
        INSERT INTO carts (user_id)
        VALUES (?)
        ON CONFLICT(user_id) DO NOTHING
        """,
        (user_id,)
    )


def get_existing_quantity(conn, user_id, dish_id):

    row = conn.execute(
        """
        SELECT quantity
        FROM cart_items
        WHERE user_id = ?
        AND dish_id = ?
        """,
        (user_id, dish_id)
    ).fetchone()

    if row is None:
        return 0

    return row["quantity"]


def ensure_dish_exists(conn, dish_id):

    row = conn.execute(
        """
        SELECT id
        FROM dishes
        WHERE id = ?
        """,
        (dish_id,)
    ).fetchone()

    if row is None:

        raise CartItemNotFoundError(
            "Dish not found."
        )


# ==========================================
# FOOD SAFETY VALIDATION
# ==========================================


def decode_dish_allergens(value):

    try:

        allergens = json.loads(value)

    except (TypeError, ValueError, RecursionError):

        return None

    if not isinstance(allergens, list):
        return None

    if any(
        not isinstance(item, str)
        for item in allergens
    ):
        return None

    return allergens



def validate_cart_dish(row, context):

    profile = context["profile"]

    issues = []

    if (
        row["restaurant_id"] is None
        or row["dish_name"] is None
    ):

        return [
            "Dish or restaurant is unavailable."
        ]

    # ======================================
    # RESTAURANT AVAILABILITY
    # ======================================

    if row["is_open"] != 1:

        issues.append(
            "Restaurant is closed."
        )

    # ======================================
    # DELIVERY CITY
    # ======================================

    effective_city = context["effective_city"]

    if effective_city:

        if not context["delivery_city_supported"]:

            issues.append(
                "Delivery city is not supported."
            )

        elif (
            row["city"].casefold()
            != effective_city.casefold()
        ):

            issues.append(
                "Restaurant is outside your delivery city."
            )

    # ======================================
    # DIETARY PREFERENCE
    # ======================================

    dish_diet = row["diet"]

    allowed_diets = context.get(
        "allowed_diets",
        [profile["diet"]]
        if profile["diet"]
        else []
    )

    if dish_diet not in (
        "veg",
        "nonveg",
        "egg"
    ):

        issues.append(
            "Dish dietary information is invalid."
        )

    elif (
        allowed_diets
        and dish_diet not in allowed_diets
    ):

        issues.append(
            "Dish conflicts with your dietary preference."
        )

    # ======================================
    # ALLERGEN SAFETY
    # ======================================

    allergens = decode_dish_allergens(
        row["allergens"]
    )

    if allergens is None:

        issues.append(
            "Dish allergen information is invalid."
        )

    else:

        allergen_result = check_allergen_conflicts(
            profile["allergens"],
            allergens
        )

        if not allergen_result["allowed"]:

            issues.append(
                allergen_result["message"]
            )

    # ======================================
    # JAIN FOOD SAFETY
    # ======================================

    if row["jain_friendly"] not in (0, 1):

        issues.append(
            "Invalid Jain-friendly information."
        )

    else:

        jain_result = check_jain_compatibility(
            profile["jain_only"],
            dish_diet,
            bool(row["jain_friendly"])
        )

        if not jain_result["allowed"]:

            issues.append(
                jain_result["message"]
            )

    # ======================================
    # SPICE PREFERENCE
    # ======================================

    spice_result = check_spice_compatibility(
        profile["max_spice"],
        row["spice_level"]
    )

    if not spice_result["allowed"]:

        issues.append(
            spice_result["message"]
        )

    # ======================================
    # MINIMUM RATING
    # ======================================

    rating = row["rating"]

    if (
        type(rating) not in (int, float)
        or not math.isfinite(rating)
        or not 0 <= rating <= 5
    ):

        issues.append(
            "Dish rating is invalid."
        )

    elif rating < profile["min_rating"]:

        issues.append(
            "Dish rating is below your preference."
        )

    # ======================================
    # DISLIKED INGREDIENTS
    # ======================================

    dish_name = " ".join(
        row["dish_name"].casefold().split()
    )

    for ingredient in profile["disliked_ingredients"]:

        ingredient = " ".join(
            ingredient.casefold().split()
        )

        if ingredient and ingredient in dish_name:

            issues.append(
                "Dish name contains a disliked ingredient."
            )

            break

    # ======================================
    # PRICE INTEGRITY
    # ======================================

    if (
        type(row["price"]) is not int
        or row["price"] < 0
    ):

        issues.append(
            "Dish price is invalid."
        )

    return issues


# ==========================================
# CART SNAPSHOT
# ==========================================


def get_cart_snapshot(conn, user_id, context):

    if context["user_id"] != user_id:

        raise CartValidationError(
            "Invalid customer context."
        )

    cart = conn.execute(
        """
        SELECT revision, updated_at
        FROM carts
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()

    rows = conn.execute(
        """
        SELECT
            ci.dish_id,
            ci.quantity,
            d.name AS dish_name,
            d.price,
            d.rating,
            d.veg_type AS diet,
            d.allergens,
            d.jain_friendly,
            d.spice_level,
            d.prep_minutes,
            r.id AS restaurant_id,
            r.name AS restaurant,
            r.city,
            r.is_open

        FROM cart_items AS ci

        LEFT JOIN dishes AS d
            ON ci.dish_id = d.id

        LEFT JOIN restaurants AS r
            ON d.restaurant_id = r.id

        WHERE ci.user_id = ?

        ORDER BY ci.dish_id
        """,
        (user_id,)
    ).fetchall()

    items = []
    issues = []
    cities = set()

    total_quantity = 0
    subtotal = 0
    invalid_price = False

    for row in rows:

        item_issues = validate_cart_dish(
            row,
            context
        )

        quantity = row["quantity"]
        price = row["price"]

        if (
            type(price) is int
            and price >= 0
        ):

            line_total = price * quantity
            subtotal += line_total

        else:

            line_total = None
            invalid_price = True

        total_quantity += quantity

        if row["city"]:

            cities.add(
                row["city"].casefold()
            )

        item = {
            "dish_id": row["dish_id"],
            "dish_name": row["dish_name"],
            "restaurant_id": row["restaurant_id"],
            "restaurant": row["restaurant"],
            "city": row["city"],
            "quantity": quantity,
            "unit_price": price,
            "line_total": line_total,
            "rating": row["rating"],
            "diet": row["diet"],
            "allergens": decode_dish_allergens(
                row["allergens"]
            ),
            "spice_level": row["spice_level"],
            "prep_minutes": row["prep_minutes"],
            "is_valid": not item_issues,
            "issues": item_issues
        }

        items.append(item)

        for issue in item_issues:

            issues.append({
                "dish_id": row["dish_id"],
                "message": issue
            })

    if len(cities) > 1:

        issues.append({
            "dish_id": None,
            "message": (
                "Cart contains dishes from multiple cities."
            )
        })

    budget = context["profile"]["preferred_budget"]

    if (
        not invalid_price
        and budget is not None
        and subtotal > budget
    ):

        issues.append({
            "dish_id": None,
            "message": "Cart exceeds your preferred budget."
        })

    if invalid_price:
        subtotal = None

    return {
        "user_id": user_id,
        "revision": cart["revision"] if cart else 0,
        "updated_at": cart["updated_at"] if cart else None,
        "items": items,
        "total_items": len(items),
        "total_quantity": total_quantity,
        "subtotal": subtotal,
        "currency": "INR",
        "pricing_scope": "dish_subtotal",
        "preferred_budget": budget,
        "effective_city": context["effective_city"],
        "is_empty": not bool(items),
        "is_valid": bool(items) and not issues,
        "issues": issues,
        "requires_additional_confirmation": (
            subtotal is not None
            and subtotal > 2000
        )
    }


def validate_cart_snapshot(snapshot):

    if snapshot["issues"]:

        raise CartConflictError(
            snapshot["issues"][0]["message"]
        )


# ==========================================
# VIEW CART
# ==========================================


def view_cart(user_id):

    with database_transaction(write=True) as conn:

        context = get_cart_customer_context(
            conn,
            user_id
        )

        user_id = context["user_id"]

        return get_cart_snapshot(
            conn,
            user_id,
            context
        )


# ==========================================
# ADD DISH TO CART
# ==========================================


def add_to_cart(user_id, dish_id, quantity=1, expected_revision=None):

    dish_id = validate_dish_id(dish_id)
    quantity = validate_quantity(quantity)

    with database_transaction(write=True) as conn:

        context = get_cart_customer_context(
            conn,
            user_id
        )

        user_id = context["user_id"]

        # Verify revision inside the active
        # write transaction before mutation.
        enforce_cart_revision(
            conn,
            user_id,
            context,
            expected_revision
        )


        ensure_dish_exists(conn, dish_id)

        ensure_cart_row(conn, user_id)

        existing_quantity = get_existing_quantity(
            conn,
            user_id,
            dish_id
        )

        new_quantity = validate_quantity(
            existing_quantity + quantity
        )

        conn.execute(
            """
            INSERT INTO cart_items (
                user_id,
                dish_id,
                quantity
            )
            VALUES (?, ?, ?)

            ON CONFLICT(user_id, dish_id)
            DO UPDATE SET
                quantity = excluded.quantity
            """,
            (
                user_id,
                dish_id,
                new_quantity
            )
        )

        snapshot = get_cart_snapshot(
            conn,
            user_id,
            context
        )

        validate_cart_snapshot(snapshot)

        return snapshot


# ==========================================
# UPDATE ITEM QUANTITY
# ==========================================


def update_cart_quantity(
    user_id,
    dish_id,
    quantity,
    expected_revision=None
):

    dish_id = validate_dish_id(dish_id)
    quantity = validate_quantity(quantity)

    with database_transaction(write=True) as conn:

        context = get_cart_customer_context(
            conn,
            user_id
        )

        user_id = context["user_id"]

        # Verify revision inside the active
        # write transaction before mutation.
        enforce_cart_revision(
            conn,
            user_id,
            context,
            expected_revision
        )


        existing_quantity = get_existing_quantity(
            conn,
            user_id,
            dish_id
        )

        if existing_quantity == 0:

            raise CartItemNotFoundError(
                "Dish is not present in your cart."
            )

        if quantity != existing_quantity:

            conn.execute(
                """
                UPDATE cart_items

                SET quantity = ?

                WHERE user_id = ?
                AND dish_id = ?
                """,
                (
                    quantity,
                    user_id,
                    dish_id
                )
            )

        snapshot = get_cart_snapshot(
            conn,
            user_id,
            context
        )

        # Reducing quantities is permitted to help
        # customers repair an invalid cart.

        if quantity > existing_quantity:

            validate_cart_snapshot(snapshot)

        return snapshot


# ==========================================
# REMOVE DISH
# ==========================================


def remove_from_cart(user_id, dish_id, expected_revision=None):

    dish_id = validate_dish_id(dish_id)

    with database_transaction(write=True) as conn:

        context = get_cart_customer_context(
            conn,
            user_id
        )

        user_id = context["user_id"]

        # Verify revision inside the active
        # write transaction before mutation.
        enforce_cart_revision(
            conn,
            user_id,
            context,
            expected_revision
        )


        cursor = conn.execute(
            """
            DELETE FROM cart_items

            WHERE user_id = ?
            AND dish_id = ?
            """,
            (user_id, dish_id)
        )

        if cursor.rowcount == 0:

            raise CartItemNotFoundError(
                "Dish is not present in your cart."
            )

        return get_cart_snapshot(
            conn,
            user_id,
            context
        )


# ==========================================
# CLEAR CART
# ==========================================


def clear_cart(user_id, expected_revision=None):

    with database_transaction(write=True) as conn:

        context = get_cart_customer_context(
            conn,
            user_id
        )

        user_id = context["user_id"]

        # Verify revision inside the active
        # write transaction before mutation.
        enforce_cart_revision(
            conn,
            user_id,
            context,
            expected_revision
        )


        conn.execute(
            """
            DELETE FROM cart_items

            WHERE user_id = ?
            """,
            (user_id,)
        )

        return get_cart_snapshot(
            conn,
            user_id,
            context
        )


# ==========================================
# ATOMIC CART ITEM REPLACEMENT
# ==========================================


def replace_cart_item(
    user_id,
    old_dish_id,
    new_dish_id,
    quantity=None,
    expected_revision=None
):

    old_dish_id = validate_dish_id(
        old_dish_id
    )

    new_dish_id = validate_dish_id(
        new_dish_id
    )

    if old_dish_id == new_dish_id:

        raise CartValidationError(
            "Use quantity update for the same dish."
        )

    if quantity is not None:

        validate_quantity(quantity)

    with database_transaction(
        write=True
    ) as conn:

        context = get_cart_customer_context(
            conn,
            user_id
        )

        user_id = context["user_id"]

        # Verify revision inside the active
        # write transaction before mutation.
        enforce_cart_revision(
            conn,
            user_id,
            context,
            expected_revision
        )


        old_quantity = get_existing_quantity(
            conn,
            user_id,
            old_dish_id
        )

        if old_quantity == 0:

            raise CartItemNotFoundError(
                "Original dish is not present "
                "in your cart."
            )

        ensure_dish_exists(
            conn,
            new_dish_id
        )

        replacement_quantity = (
            old_quantity
            if quantity is None
            else quantity
        )

        existing_new_quantity = (
            get_existing_quantity(
                conn,
                user_id,
                new_dish_id
            )
        )

        final_quantity = validate_quantity(
            replacement_quantity
            + existing_new_quantity
        )

        conn.execute(
            """
            DELETE FROM cart_items

            WHERE user_id = ?
            AND dish_id = ?
            """,
            (
                user_id,
                old_dish_id
            )
        )

        conn.execute(
            """
            INSERT INTO cart_items (
                user_id,
                dish_id,
                quantity
            )
            VALUES (?, ?, ?)

            ON CONFLICT(user_id, dish_id)
            DO UPDATE SET
                quantity = excluded.quantity
            """,
            (
                user_id,
                new_dish_id,
                final_quantity
            )
        )

        snapshot = get_cart_snapshot(
            conn,
            user_id,
            context
        )

        validate_cart_snapshot(
            snapshot
        )

        return snapshot


# ==========================================
# ATOMIC CART REVISION PROTECTION
# ==========================================


def enforce_cart_revision(
    conn,
    user_id,
    context,
    expected_revision=None
):

    if expected_revision is None:

        return

    if (

        isinstance(expected_revision, bool)

        or not isinstance(expected_revision, int)

        or expected_revision < 0
    ):

        raise CartValidationError(
            "Invalid expected cart revision."
        )

    snapshot = get_cart_snapshot(
        conn,
        user_id,
        context
    )

    current_revision = snapshot["revision"]

    if (

        isinstance(current_revision, bool)

        or not isinstance(current_revision, int)

        or current_revision < 0
    ):

        raise CartConflictError(
            "Current cart revision could not be verified."
        )

    if current_revision != expected_revision:

        raise CartConflictError(
            "Your cart changed after approval. "
            "Please review it and approve again."
        )
