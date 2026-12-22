import math

from app.database import get_connection


EARTH_RADIUS_KM = 6371

AVERAGE_SPEED_KMPH = 20

ROAD_DISTANCE_FACTOR = 1.3


def validate_coordinates(lat, lng):

    if not math.isfinite(lat):
        raise ValueError("Invalid latitude")

    if not math.isfinite(lng):
        raise ValueError("Invalid longitude")

    if not -90 <= lat <= 90:
        raise ValueError("Invalid latitude")

    if not -180 <= lng <= 180:
        raise ValueError("Invalid longitude")


def calculate_distance(lat1, lng1, lat2, lng2):

    validate_coordinates(lat1, lng1)
    validate_coordinates(lat2, lng2)

    lat1 = math.radians(lat1)
    lng1 = math.radians(lng1)

    lat2 = math.radians(lat2)
    lng2 = math.radians(lng2)

    delta_lat = lat2 - lat1
    delta_lng = lng2 - lng1

    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(delta_lng / 2) ** 2
    )

    a = max(0, min(1, a))

    c = 2 * math.atan2(
        math.sqrt(a),
        math.sqrt(1 - a)
    )

    distance = EARTH_RADIUS_KM * c

    return distance


def estimate_delivery(
    dish_id,
    customer_lat,
    customer_lng
):

    validate_coordinates(
        customer_lat,
        customer_lng
    )

    conn = get_connection()

    try:

        dish = conn.execute("""
            SELECT
                d.id AS dish_id,
                d.name AS dish_name,
                d.prep_minutes,
                r.id AS restaurant_id,
                r.name AS restaurant_name,
                r.city,
                r.lat,
                r.lng,
                r.is_open

            FROM dishes AS d

            JOIN restaurants AS r
                ON d.restaurant_id = r.id

            WHERE d.id = ?
        """, (dish_id,)).fetchone()

        if dish is None:

            return {
                "error": "Dish not found"
            }

        if not dish["is_open"]:

            return {
                "error": "Restaurant is closed"
            }

        distance = calculate_distance(
            dish["lat"],
            dish["lng"],
            customer_lat,
            customer_lng
        )

        road_distance = (
            distance * ROAD_DISTANCE_FACTOR
        )

        travel_minutes = math.ceil(
            road_distance
            / AVERAGE_SPEED_KMPH
            * 60
        )

        prep_minutes = dish["prep_minutes"]

        total_eta = (
            prep_minutes + travel_minutes
        )

        return {
            "dish_id": dish["dish_id"],
            "dish_name": dish["dish_name"],
            "restaurant_id": dish["restaurant_id"],
            "restaurant": dish["restaurant_name"],
            "city": dish["city"],
            "distance_km": round(distance, 2),
            "estimated_road_km": round(
                road_distance, 2
            ),
            "prep_minutes": prep_minutes,
            "travel_minutes": travel_minutes,
            "eta_minutes": total_eta,
            "estimate_type": "approximate",
            "live_traffic": False
        }

    finally:

        conn.close()