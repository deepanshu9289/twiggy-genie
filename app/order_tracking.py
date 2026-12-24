
import asyncio
import json
import logging
import sqlite3
import time

from contextlib import asynccontextmanager

from datetime import datetime, timezone

from uuid import UUID

from app.transaction_manager import (
    database_transaction
)

from app.profile_service import (
    ensure_active_profile_customer
)

from app.order_service import (
    OrderError,
    OrderDataIntegrityError
)


logger = logging.getLogger(__name__)


# ==========================================
# SIMULATOR CONFIGURATION
# ==========================================


ACCEPTANCE_SECONDS = 5

PREPARATION_START_SECONDS = 15

SECONDS_PER_SIMULATED_MINUTE = 1

MINIMUM_STAGE_SECONDS = 5

SIMULATOR_POLL_SECONDS = 2


ORDER_STATUSES = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED"
)


TERMINAL_STATUSES = (
    "DELIVERED",
    "CANCELLED"
)


CANCELLABLE_STATUSES = (
    "PLACED",
    "ACCEPTED"
)


# ==========================================
# ORDER TRACKING EXCEPTIONS
# ==========================================


class OrderTrackingError(OrderError):
    pass


class OrderNotFoundError(OrderTrackingError):
    pass


class OrderCancellationError(OrderTrackingError):
    pass


class OrderTrackingValidationError(OrderTrackingError):
    pass


# ==========================================
# INPUT VALIDATION
# ==========================================


def normalize_order_id(order_id):

    if not isinstance(order_id, str):

        raise OrderNotFoundError(
            "Order not found."
        )

    normalized = order_id.strip().lower()

    try:

        parsed = UUID(normalized)

    except ValueError as error:

        raise OrderNotFoundError(
            "Order not found."
        ) from error

    if str(parsed) != normalized:

        raise OrderNotFoundError(
            "Order not found."
        )

    return normalized


def validate_history_pagination(limit, offset):

    if type(limit) is not int or not 1 <= limit <= 100:

        raise OrderTrackingValidationError(
            "Limit must be between 1 and 100."
        )

    if type(offset) is not int or offset < 0:

        raise OrderTrackingValidationError(
            "Offset must be a non-negative integer."
        )


# ==========================================
# TIME UTILITIES
# ==========================================


def parse_order_timestamp(value):

    try:

        parsed = datetime.strptime(
            value,
            "%Y-%m-%d %H:%M:%S"
        )

        return int(
            parsed.replace(
                tzinfo=timezone.utc
            ).timestamp()
        )

    except (ValueError, TypeError) as error:

        raise OrderDataIntegrityError(
            "Stored order timestamp is invalid."
        ) from error


def format_order_timestamp(timestamp):

    return datetime.fromtimestamp(
        timestamp,
        tz=timezone.utc
    ).strftime(
        "%Y-%m-%d %H:%M:%S"
    )


# ==========================================
# ORDER OWNERSHIP
# ==========================================


def get_customer_order_row(
    conn,
    user_id,
    order_id
):

    user_id = ensure_active_profile_customer(
        conn,
        user_id
    )

    order_id = normalize_order_id(
        order_id
    )

    order = conn.execute(
        """
        SELECT *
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

        raise OrderNotFoundError(
            "Order not found."
        )

    return order


# ==========================================
# DELIVERY SNAPSHOT VALIDATION
# ==========================================


def read_delivery_snapshot(order):

    try:

        snapshot = json.loads(
            order["delivery_snapshot_json"]
        )

        if not isinstance(snapshot, dict):

            raise ValueError()

        address = snapshot["delivery_address"]

        estimates = snapshot["delivery_estimates"]

        eta = snapshot["eta_minutes"]

        if not isinstance(address, dict):

            raise ValueError()

        if (
            not isinstance(estimates, list)
            or not estimates
        ):

            raise ValueError()

        if type(eta) is not int or eta < 0:

            raise ValueError()

        for estimate in estimates:

            if not isinstance(estimate, dict):

                raise ValueError()

            for field in (
                "prep_minutes",
                "travel_minutes",
                "eta_minutes"
            ):

                value = estimate[field]

                if type(value) is not int or value < 0:

                    raise ValueError()

        if snapshot["order_mode"] != "simulation":

            raise ValueError()

    except (
        ValueError,
        TypeError,
        KeyError,
        RecursionError
    ) as error:

        raise OrderDataIntegrityError(
            "Stored delivery snapshot is invalid."
        ) from error

    return snapshot


# ==========================================
# SIMULATION SCHEDULE
# ==========================================


def get_simulation_schedule(order):

    snapshot = read_delivery_snapshot(
        order
    )

    placed_at = parse_order_timestamp(
        order["created_at"]
    )

    estimates = snapshot["delivery_estimates"]

    prep_minutes = max(
        estimate["prep_minutes"]
        for estimate in estimates
    )

    travel_minutes = max(
        estimate["travel_minutes"]
        for estimate in estimates
    )

    accepted_at = (
        placed_at + ACCEPTANCE_SECONDS
    )

    preparing_at = (
        placed_at + PREPARATION_START_SECONDS
    )

    out_for_delivery_at = (
        preparing_at
        + max(
            MINIMUM_STAGE_SECONDS,
            prep_minutes
            * SECONDS_PER_SIMULATED_MINUTE
        )
    )

    delivered_at = (
        out_for_delivery_at
        + max(
            MINIMUM_STAGE_SECONDS,
            travel_minutes
            * SECONDS_PER_SIMULATED_MINUTE
        )
    )

    return {
        "PLACED": placed_at,
        "ACCEPTED": accepted_at,
        "PREPARING": preparing_at,
        "OUT_FOR_DELIVERY": out_for_delivery_at,
        "DELIVERED": delivered_at
    }


# ==========================================
# ATOMIC STATUS TRANSITION
# ==========================================


def transition_order_status(
    conn,
    order_id,
    previous_status,
    new_status,
    timestamp
):

    if new_status == "CANCELLED":

        allowed = (
            previous_status in CANCELLABLE_STATUSES
        )

    else:

        allowed = (
            previous_status in ORDER_STATUSES
            and previous_status != "DELIVERED"
            and new_status == ORDER_STATUSES[
                ORDER_STATUSES.index(
                    previous_status
                ) + 1
            ]
        )

    if not allowed:

        raise OrderDataIntegrityError(
            "Invalid order status transition."
        )

    updated_at = format_order_timestamp(
        timestamp
    )

    cursor = conn.execute(
        """
        UPDATE orders

        SET status = ?,
            updated_at = ?

        WHERE id = ?
        AND status = ?
        """,
        (
            new_status,
            updated_at,
            order_id,
            previous_status
        )
    )

    if cursor.rowcount != 1:

        raise OrderDataIntegrityError(
            "Concurrent order status change detected."
        )

    conn.execute(
        """
        INSERT INTO order_status_events (
            order_id,
            status,
            created_at
        )
        VALUES (?, ?, ?)
        """,
        (
            order_id,
            new_status,
            updated_at
        )
    )


# ==========================================
# ADVANCE ORDER SIMULATION
# ==========================================


def advance_order_status(
    conn,
    order,
    now=None
):

    if now is None:

        now = int(time.time())

    status = order["status"]

    if status in TERMINAL_STATUSES:

        return order

    if status not in ORDER_STATUSES:

        raise OrderDataIntegrityError(
            "Stored order status is invalid."
        )

    schedule = get_simulation_schedule(
        order
    )

    current_index = ORDER_STATUSES.index(
        status
    )

    for next_status in ORDER_STATUSES[
        current_index + 1:
    ]:

        due_at = schedule[next_status]

        if now < due_at:

            break

        transition_order_status(
            conn,
            order["id"],
            status,
            next_status,
            due_at
        )

        status = next_status

    updated_order = conn.execute(
        """
        SELECT *
        FROM orders
        WHERE id = ?
        """,
        (order["id"],)
    ).fetchone()

    if updated_order is None:

        raise OrderDataIntegrityError(
            "Order could not be verified."
        )

    return updated_order


# ==========================================
# READ ORDER ITEMS
# ==========================================


def get_order_items(conn, order_id):

    rows = conn.execute(
        """
        SELECT
            dish_id,
            restaurant_id,
            dish_name,
            restaurant_name,
            quantity,
            unit_price

        FROM order_items

        WHERE order_id = ?

        ORDER BY dish_id
        """,
        (order_id,)
    ).fetchall()

    return [
        {
            **dict(row),

            "line_total": (
                row["quantity"]
                * row["unit_price"]
            )
        }
        for row in rows
    ]


# ==========================================
# READ STATUS TIMELINE
# ==========================================


def get_order_status_history(
    conn,
    order_id
):

    rows = conn.execute(
        """
        SELECT
            status,
            created_at

        FROM order_status_events

        WHERE order_id = ?

        ORDER BY id
        """,
        (order_id,)
    ).fetchall()

    return [
        dict(row)
        for row in rows
    ]


# ==========================================
# SERIALIZE ORDER
# ==========================================


def serialize_tracked_order(
    conn,
    order
):

    items = get_order_items(
        conn,
        order["id"]
    )

    history = get_order_status_history(
        conn,
        order["id"]
    )

    delivery = read_delivery_snapshot(
        order
    )

    if (
        not items
        or not history
        or history[-1]["status"] != order["status"]
    ):

        raise OrderDataIntegrityError(
            "Order history or items are incomplete."
        )

    calculated_total = sum(
        item["line_total"]
        for item in items
    )

    if calculated_total != order["total_price"]:

        raise OrderDataIntegrityError(
            "Order total verification failed."
        )

    schedule = get_simulation_schedule(
        order
    )

    return {
        "order_id": order["id"],

        "user_id": order["user_id"],

        "status": order["status"],

        "items": items,

        "total_items": len(items),

        "total_quantity": sum(
            item["quantity"]
            for item in items
        ),

        "total_price": order["total_price"],

        "currency": "INR",

        "pricing_scope": "dish_subtotal",

        "delivery_address": (
            delivery["delivery_address"]
        ),

        "delivery_estimates": (
            delivery["delivery_estimates"]
        ),

        "eta_minutes": delivery["eta_minutes"],

        "estimate_type": "approximate",

        "live_traffic": False,

        "platform": "twiggy",

        "order_mode": "simulation",

        "simulation_schedule": schedule,

        "status_history": history,

        "can_cancel": (
            order["status"] in CANCELLABLE_STATUSES
        ),

        "is_terminal": (
            order["status"] in TERMINAL_STATUSES
        ),

        "created_at": order["created_at"],

        "updated_at": order["updated_at"]
    }


# ==========================================
# TRACK ORDER
# ==========================================


def track_order(user_id, order_id):

    with database_transaction(
        write=True
    ) as conn:

        order = get_customer_order_row(
            conn,
            user_id,
            order_id
        )

        order = advance_order_status(
            conn,
            order
        )

        return serialize_tracked_order(
            conn,
            order
        )


# ==========================================
# CUSTOMER ORDER HISTORY
# ==========================================


def get_order_history(
    user_id,
    limit=20,
    offset=0
):

    validate_history_pagination(
        limit,
        offset
    )

    with database_transaction(
        write=True
    ) as conn:

        user_id = ensure_active_profile_customer(
            conn,
            user_id
        )

        total_orders = conn.execute(
            """
            SELECT COUNT(*)
            FROM orders
            WHERE user_id = ?
            """,
            (user_id,)
        ).fetchone()[0]

        rows = conn.execute(
            """
            SELECT *
            FROM orders

            WHERE user_id = ?

            ORDER BY created_at DESC, id DESC

            LIMIT ?
            OFFSET ?
            """,
            (
                user_id,
                limit,
                offset
            )
        ).fetchall()

        now = int(time.time())

        orders = []

        for row in rows:

            updated = advance_order_status(
                conn,
                row,
                now
            )

            orders.append(
                serialize_tracked_order(
                    conn,
                    updated
                )
            )

        return {
            "user_id": user_id,
            "total_orders": total_orders,
            "returned_orders": len(orders),
            "limit": limit,
            "offset": offset,
            "orders": orders
        }


# ==========================================
# CANCEL ORDER
# ==========================================


def cancel_order(user_id, order_id):

    rejection = None

    result = None

    with database_transaction(
        write=True
    ) as conn:

        order = get_customer_order_row(
            conn,
            user_id,
            order_id
        )

        now = int(time.time())

        order = advance_order_status(
            conn,
            order,
            now
        )

        status = order["status"]

        if status == "CANCELLED":

            result = serialize_tracked_order(
                conn,
                order
            )

        elif status not in CANCELLABLE_STATUSES:

            rejection = (
                "Order cannot be cancelled "
                "after preparation has started."
            )

        else:

            transition_order_status(
                conn,
                order["id"],
                status,
                "CANCELLED",
                max(
                    now,
                    parse_order_timestamp(
                        order["updated_at"]
                    )
                )
            )

            order = get_customer_order_row(
                conn,
                user_id,
                order_id
            )

            result = serialize_tracked_order(
                conn,
                order
            )

    # Preserve any valid automatic transitions
    # even if the cancellation is rejected.

    if rejection:

        raise OrderCancellationError(
            rejection
        )

    return result


# ==========================================
# BACKGROUND SIMULATOR
# ==========================================


def advance_due_orders(now=None):

    if now is None:

        now = int(time.time())

    with database_transaction() as conn:

        rows = conn.execute(
            """
            SELECT id

            FROM orders

            WHERE status IN (
                'PLACED',
                'ACCEPTED',
                'PREPARING',
                'OUT_FOR_DELIVERY'
            )

            ORDER BY created_at, id
            """
        ).fetchall()

    advanced_orders = 0

    for row in rows:

        try:

            with database_transaction(
                write=True
            ) as conn:

                order = conn.execute(
                    """
                    SELECT *
                    FROM orders
                    WHERE id = ?
                    """,
                    (row["id"],)
                ).fetchone()

                if order is None:

                    continue

                old_status = order["status"]

                updated = advance_order_status(
                    conn,
                    order,
                    now
                )

                changed = (
                    updated["status"] != old_status
                )

            if changed:

                advanced_orders += 1

        except (
            OrderDataIntegrityError,
            sqlite3.Error
        ):

            logger.exception(
                "Order simulator update failed."
            )

    return advanced_orders


async def run_order_simulator(stop_event):

    while not stop_event.is_set():

        try:

            await asyncio.to_thread(
                advance_due_orders
            )

        except Exception:

            logger.exception(
                "Order simulator iteration failed."
            )

        try:

            await asyncio.wait_for(
                stop_event.wait(),
                timeout=SIMULATOR_POLL_SECONDS
            )

        except asyncio.TimeoutError:

            continue


# ==========================================
# FASTAPI APPLICATION LIFESPAN
# ==========================================


@asynccontextmanager
async def order_simulator_lifespan(app):

    stop_event = asyncio.Event()

    task = asyncio.create_task(
        run_order_simulator(
            stop_event
        )
    )

    try:

        yield

    finally:

        stop_event.set()

        await task
