from uuid import uuid4
import json
import math
import secrets
import time

from app.transaction_manager import database_transaction

from app.profile_service import (
    ensure_active_profile_customer
)

from app.cart_service import (
    get_cart_customer_context,
    get_cart_snapshot,
    validate_cart_snapshot,
    CartConflictError
)

from app.delivery_service import (
    calculate_distance,
    ROAD_DISTANCE_FACTOR,
    AVERAGE_SPEED_KMPH
)


CONFIRMATION_TTL_SECONDS = 300

HIGH_VALUE_ORDER_THRESHOLD = 2000


# ==========================================
# ORDER EXCEPTIONS
# ==========================================


class OrderError(ValueError):
    pass


class OrderPreviewError(OrderError):
    pass


class OrderConfirmationError(OrderError):
    pass


class OrderConfirmationNotFoundError(OrderConfirmationError):
    pass


class OrderDataIntegrityError(OrderError):
    pass


# ==========================================
# SNAPSHOT SERIALIZATION
# ==========================================


def serialize_order_snapshot(snapshot):

    return json.dumps(
        snapshot,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False
    )


# ==========================================
# DELIVERY ADDRESS VALIDATION
# ==========================================


def build_delivery_address(context):

    address = context["default_address"]

    if address is None:

        raise OrderPreviewError(
            "Add a default delivery address before ordering."
        )

    if address["user_id"] != context["user_id"]:

        raise OrderDataIntegrityError(
            "Delivery address ownership verification failed."
        )

    if not context["eta_available"]:

        raise OrderPreviewError(
            "Delivery location is unavailable or unsupported."
        )

    return {
        field: address[field]
        for field in (
            "id",
            "label",
            "recipient_name",
            "phone",
            "address_line1",
            "address_line2",
            "landmark",
            "city",
            "state",
            "postal_code",
            "latitude",
            "longitude"
        )
    }


# ==========================================
# DELIVERY ESTIMATION
# ==========================================


def build_delivery_estimates(
    conn,
    items,
    address
):

    restaurants = {}

    for item in items:

        restaurant_id = item["restaurant_id"]

        prep_minutes = item["prep_minutes"]

        if (
            type(prep_minutes) is not int
            or prep_minutes < 0
        ):

            raise OrderPreviewError(
                "Invalid food preparation information."
            )

        restaurants[restaurant_id] = max(
            restaurants.get(restaurant_id, 0),
            prep_minutes
        )

    estimates = []

    for restaurant_id in sorted(restaurants):

        restaurant = conn.execute(
            """
            SELECT
                id,
                name,
                city,
                lat,
                lng,
                is_open

            FROM restaurants

            WHERE id = ?
            """,
            (restaurant_id,)
        ).fetchone()

        if restaurant is None:

            raise OrderPreviewError(
                "Restaurant is unavailable."
            )

        if restaurant["is_open"] != 1:

            raise OrderPreviewError(
                "Restaurant is closed."
            )

        if (
            restaurant["city"].casefold()
            != address["city"].casefold()
        ):

            raise OrderPreviewError(
                "Restaurant is outside your delivery city."
            )

        coordinates = (
            restaurant["lat"],
            restaurant["lng"],
            address["latitude"],
            address["longitude"]
        )

        if any(
            type(value) not in (int, float)
            or not math.isfinite(value)
            for value in coordinates
        ):

            raise OrderPreviewError(
                "Delivery coordinates are invalid."
            )

        try:

            distance = calculate_distance(
                *coordinates
            )

        except ValueError as error:

            raise OrderPreviewError(
                "Delivery location is invalid."
            ) from error

        road_distance = (
            distance * ROAD_DISTANCE_FACTOR
        )

        travel_minutes = math.ceil(
            road_distance
            / AVERAGE_SPEED_KMPH
            * 60
        )

        prep_minutes = restaurants[restaurant_id]

        estimates.append({
            "restaurant_id": restaurant_id,
            "restaurant": restaurant["name"],
            "distance_km": round(distance, 2),
            "estimated_road_km": round(
                road_distance, 2
            ),
            "prep_minutes": prep_minutes,
            "travel_minutes": travel_minutes,
            "eta_minutes": (
                prep_minutes + travel_minutes
            ),
            "estimate_type": "approximate",
            "live_traffic": False
        })

    return estimates


# ==========================================
# BUILD VERIFIED ORDER SNAPSHOT
# ==========================================


def build_order_snapshot(conn, user_id):

    context = get_cart_customer_context(
        conn,
        user_id
    )

    user_id = context["user_id"]

    cart = get_cart_snapshot(
        conn,
        user_id,
        context
    )

    if cart["is_empty"]:

        raise OrderPreviewError(
            "Cannot preview an empty cart."
        )

    validate_cart_snapshot(cart)

    address = build_delivery_address(
        context
    )

    estimates = build_delivery_estimates(
        conn,
        cart["items"],
        address
    )

    total_price = cart["subtotal"]

    if (
        type(total_price) is not int
        or total_price < 0
    ):

        raise OrderDataIntegrityError(
            "Invalid order total."
        )

    profile = context["profile"]

    # Store the relevant preferences so that
    # changes invalidate an earlier preview.

    profile_policy = {
        field: profile[field]
        for field in (
            "preferred_city",
            "diet",
            "allergens",
            "disliked_ingredients",
            "jain_only",
            "max_spice",
            "preferred_budget",
            "min_rating",
            "preferred_platform"
        )
    }

    return {
        "schema_version": 1,
        "user_id": user_id,
        "cart_revision": cart["revision"],
        "items": cart["items"],
        "total_items": cart["total_items"],
        "total_quantity": cart["total_quantity"],
        "total_price": total_price,
        "currency": "INR",
        "pricing_scope": "dish_subtotal",
        "delivery_address": address,
        "delivery_estimates": estimates,
        "eta_minutes": max(
            estimate["eta_minutes"]
            for estimate in estimates
        ),
        "estimate_type": "approximate",
        "live_traffic": False,
        "profile_policy": profile_policy,
        "platform": "twiggy",
        "order_mode": "simulation",
        "requires_additional_confirmation": (
            total_price > HIGH_VALUE_ORDER_THRESHOLD
        )
    }


# ==========================================
# ISSUE CONFIRMATION ID
# ==========================================


def issue_order_confirmation(
    conn,
    user_id,
    snapshot,
    stage="initial",
    expires_at=None
):

    if snapshot["user_id"] != user_id:

        raise OrderDataIntegrityError(
            "Order snapshot ownership verification failed."
        )

    if stage not in (
        "initial",
        "high_value_confirmation"
    ):

        raise OrderConfirmationError(
            "Invalid confirmation stage."
        )

    if (
        stage == "high_value_confirmation"
        and not snapshot[
            "requires_additional_confirmation"
        ]
    ):

        raise OrderConfirmationError(
            "Additional confirmation is not required."
        )

    created_at = int(time.time())

    maximum_expiry = (
        created_at + CONFIRMATION_TTL_SECONDS
    )

    if expires_at is None:

        expires_at = maximum_expiry

    else:

        expires_at = min(
            expires_at,
            maximum_expiry
        )

    if expires_at <= created_at:

        raise OrderConfirmationError(
            "Order confirmation has expired."
        )

    confirmation_id = secrets.token_urlsafe(32)

    payload = {
        "stage": stage,
        "snapshot": snapshot
    }

    conn.execute(
        """
        INSERT INTO order_confirmations (
            id,
            user_id,
            cart_revision,
            snapshot_json,
            total_price,
            created_at,
            expires_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            confirmation_id,
            user_id,
            snapshot["cart_revision"],
            serialize_order_snapshot(payload),
            snapshot["total_price"],
            created_at,
            expires_at
        )
    )

    return {
        "confirmation_id": confirmation_id,
        "confirmation_stage": stage,
        "created_at": created_at,
        "expires_at": expires_at
    }


# ==========================================
# VALIDATE CONFIRMATION
# ==========================================


def validate_order_confirmation(
    conn,
    user_id,
    confirmation_id
):

    user_id = ensure_active_profile_customer(
        conn,
        user_id
    )

    if (
        not isinstance(confirmation_id, str)
        or len(confirmation_id) != 43
    ):

        raise OrderConfirmationNotFoundError(
            "Order confirmation not found."
        )

    row = conn.execute(
        """
        SELECT *
        FROM order_confirmations
        WHERE id = ?
        AND user_id = ?
        """,
        (
            confirmation_id,
            user_id
        )
    ).fetchone()

    if row is None:

        raise OrderConfirmationNotFoundError(
            "Order confirmation not found."
        )

    if row["used_at"] is not None:

        raise OrderConfirmationError(
            "Confirmation has already been used."
        )

    if int(time.time()) >= row["expires_at"]:

        raise OrderConfirmationError(
            "Confirmation has expired. Preview again."
        )

    try:

        payload = json.loads(
            row["snapshot_json"]
        )

        stored_snapshot = payload["snapshot"]
        stage = payload["stage"]

        if (
            not isinstance(stored_snapshot, dict)
            or stage not in (
                "initial",
                "high_value_confirmation"
            )
            or stored_snapshot["user_id"] != user_id
            or stored_snapshot["total_price"]
            != row["total_price"]
            or stored_snapshot["cart_revision"]
            != row["cart_revision"]
        ):

            raise ValueError(
                "Invalid stored confirmation."
            )

    except (
        ValueError,
        TypeError,
        KeyError,
        RecursionError
    ) as error:

        raise OrderDataIntegrityError(
            "Stored confirmation data is invalid."
        ) from error

    try:

        current_snapshot = build_order_snapshot(
            conn,
            user_id
        )

    except (
        OrderPreviewError,
        CartConflictError
    ) as error:

        raise OrderConfirmationError(
            "Order conditions changed. Preview again."
        ) from error

    if (
        serialize_order_snapshot(stored_snapshot)
        != serialize_order_snapshot(current_snapshot)
    ):

        raise OrderConfirmationError(
            "Cart, prices, address or preferences changed. "
            "Preview the order again."
        )

    if int(time.time()) >= row["expires_at"]:

        raise OrderConfirmationError(
            "Confirmation has expired. Preview again."
        )

    return row, current_snapshot, stage


# ==========================================
# PREVIEW ORDER
# ==========================================


def preview_order(user_id):

    with database_transaction(write=True) as conn:

        snapshot = build_order_snapshot(
            conn,
            user_id
        )

        confirmation = issue_order_confirmation(
            conn,
            snapshot["user_id"],
            snapshot
        )

        response = {
            key: value
            for key, value in snapshot.items()
            if key != "profile_policy"
        }

        response.update(confirmation)

        response["status"] = "AWAITING_CONFIRMATION"

        response["order_placed"] = False

        response["allergen_notice"] = (
            "Safety checks use recorded dataset information. "
            "Complete ingredients and cross-contamination "
            "cannot be independently verified."
        )

        return response

# ==========================================
# SINGLE-USE CONFIRMATION
# ==========================================


def consume_order_confirmation(
    conn,
    user_id,
    confirmation_id
):

    used_at = int(time.time())

    cursor = conn.execute(
        """
        UPDATE order_confirmations

        SET used_at = ?

        WHERE id = ?
        AND user_id = ?
        AND used_at IS NULL
        AND created_at <= ?
        AND expires_at > ?
        """,
        (
            used_at,
            confirmation_id,
            user_id,
            used_at,
            used_at
        )
    )

    if cursor.rowcount != 1:

        raise OrderConfirmationError(
            "Confirmation is expired, invalid "
            "or already used."
        )

    return used_at


# ==========================================
# HIGH-VALUE ORDER CONFIRMATION
# ==========================================


def request_additional_confirmation(
    conn,
    user_id,
    confirmation_row,
    snapshot
):

    consume_order_confirmation(
        conn,
        user_id,
        confirmation_row["id"]
    )

    second_confirmation = issue_order_confirmation(
        conn,
        user_id,
        snapshot,
        stage="high_value_confirmation",
        expires_at=confirmation_row["expires_at"]
    )

    return {
        **second_confirmation,

        "status": "AWAITING_ADDITIONAL_CONFIRMATION",

        "order_placed": False,

        "total_price": snapshot["total_price"],

        "currency": snapshot["currency"],

        "pricing_scope": snapshot["pricing_scope"],

        "items": snapshot["items"],

        "eta_minutes": snapshot["eta_minutes"],

        "platform": "twiggy",

        "order_mode": "simulation",

        "requires_additional_confirmation": True,

        "message": (
            "Your order exceeds Rs. 2,000. "
            "Please explicitly confirm again "
            "before placing the order."
        )
    }


# ==========================================
# CREATE ORDER RECORD
# ==========================================


def create_order_record(
    conn,
    user_id,
    confirmation_id,
    snapshot
):

    order_id = str(uuid4())

    delivery_snapshot = {
        "delivery_address": (
            snapshot["delivery_address"]
        ),

        "delivery_estimates": (
            snapshot["delivery_estimates"]
        ),

        "eta_minutes": snapshot["eta_minutes"],

        "estimate_type": snapshot["estimate_type"],

        "live_traffic": False,

        "currency": "INR",

        "pricing_scope": "dish_subtotal",

        "platform": "twiggy",

        "order_mode": "simulation"
    }

    conn.execute(
        """
        INSERT INTO orders (
            id,
            user_id,
            confirmation_id,
            status,
            total_price,
            delivery_snapshot_json
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            order_id,
            user_id,
            confirmation_id,
            "PLACED",
            snapshot["total_price"],
            serialize_order_snapshot(
                delivery_snapshot
            )
        )
    )

    conn.executemany(
        """
        INSERT INTO order_items (
            order_id,
            dish_id,
            restaurant_id,
            dish_name,
            restaurant_name,
            quantity,
            unit_price
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                order_id,
                item["dish_id"],
                item["restaurant_id"],
                item["dish_name"],
                item["restaurant"],
                item["quantity"],
                item["unit_price"]
            )
            for item in snapshot["items"]
        ]
    )

    conn.execute(
        """
        INSERT INTO order_status_events (
            order_id,
            status
        )
        VALUES (?, ?)
        """,
        (
            order_id,
            "PLACED"
        )
    )

    return order_id


# ==========================================
# CLEAR PURCHASED CART
# ==========================================


def clear_purchased_cart(
    conn,
    user_id,
    expected_items
):

    cursor = conn.execute(
        """
        DELETE FROM cart_items
        WHERE user_id = ?
        """,
        (user_id,)
    )

    if cursor.rowcount != expected_items:

        raise OrderDataIntegrityError(
            "Cart changed during order placement."
        )


# ==========================================
# SECURE ORDER PLACEMENT
# ==========================================


def place_order(
    user_id,
    confirmation_id,
    confirm=False
):

    if confirm is not True:

        raise OrderConfirmationError(
            "Explicit customer confirmation is required."
        )

    with database_transaction(
        write=True
    ) as conn:

        user_id = ensure_active_profile_customer(
            conn,
            user_id
        )

        (
            confirmation_row,
            snapshot,
            stage

        ) = validate_order_confirmation(
            conn,
            user_id,
            confirmation_id
        )

        # Orders above Rs. 2,000 require
        # a separate second confirmation.

        if snapshot[
            "requires_additional_confirmation"
        ]:

            if stage == "initial":

                return request_additional_confirmation(
                    conn,
                    user_id,
                    confirmation_row,
                    snapshot
                )

            if stage != "high_value_confirmation":

                raise OrderConfirmationError(
                    "Additional confirmation is required."
                )

        elif stage != "initial":

            raise OrderConfirmationError(
                "Invalid order confirmation stage."
            )

        # Consume the confirmation and create
        # the order in one atomic transaction.

        consume_order_confirmation(
            conn,
            user_id,
            confirmation_id
        )

        order_id = create_order_record(
            conn,
            user_id,
            confirmation_id,
            snapshot
        )

        clear_purchased_cart(
            conn,
            user_id,
            snapshot["total_items"]
        )

        order = conn.execute(
            """
            SELECT
                id,
                status,
                created_at,
                updated_at

            FROM orders

            WHERE id = ?
            AND user_id = ?
            """,
            (
                order_id,
                user_id
            )
        ).fetchone()

        if order is None:

            raise OrderDataIntegrityError(
                "Created order could not be verified."
            )

        return {

            "order_id": order["id"],

            "user_id": user_id,

            "status": order["status"],

            "order_placed": True,

            "items": snapshot["items"],

            "total_items": snapshot["total_items"],

            "total_quantity": snapshot["total_quantity"],

            "total_price": snapshot["total_price"],

            "currency": snapshot["currency"],

            "pricing_scope": snapshot["pricing_scope"],

            "delivery_address": (
                snapshot["delivery_address"]
            ),

            "delivery_estimates": (
                snapshot["delivery_estimates"]
            ),

            "eta_minutes": snapshot["eta_minutes"],

            "estimate_type": "approximate",

            "live_traffic": False,

            "platform": "twiggy",

            "order_mode": "simulation",

            "requires_additional_confirmation": False,

            "created_at": order["created_at"],

            "updated_at": order["updated_at"],

            "message": (
                "Simulated Twiggy order placed successfully."
            )
        }
