
import json

from app.database import get_connection


def get_restaurants(city=""):

    conn = get_connection()

    try:

        sql = """
            SELECT *
            FROM restaurants
            WHERE is_open = 1
        """

        params = []

        if city:
            sql += " AND lower(city) = lower(?)"
            params.append(city)

        sql += " ORDER BY rating DESC, id ASC"

        rows = conn.execute(
            sql, params
        ).fetchall()

        results = []

        for row in rows:

            restaurant = dict(row)

            restaurant["cuisine"] = json.loads(
                restaurant["cuisine"]
            )

            restaurant["open_hours"] = json.loads(
                restaurant["open_hours"]
            )

            restaurant["is_open"] = bool(
                restaurant["is_open"]
            )

            results.append(restaurant)

        return results

    finally:
        conn.close()


def get_menu(restaurant_id):

    conn = get_connection()

    try:

        restaurant = conn.execute("""
            SELECT id, name, is_open
            FROM restaurants
            WHERE id = ?
        """, (restaurant_id,)).fetchone()

        if restaurant is None:
            return {
                "error": "Restaurant not found"
            }

        rows = conn.execute("""
            SELECT *
            FROM dishes
            WHERE restaurant_id = ?
            ORDER BY rating DESC, id ASC
        """, (restaurant_id,)).fetchall()

        menu = []

        for row in rows:

            dish = dict(row)

            dish["allergens"] = json.loads(
                dish["allergens"]
            )

            dish["jain_friendly"] = bool(
                dish["jain_friendly"]
            )

            menu.append(dish)

        return {
            "restaurant_id": restaurant["id"],
            "restaurant_name": restaurant["name"],
            "is_open": bool(restaurant["is_open"]),
            "total_dishes": len(menu),
            "menu": menu
        }

    finally:
        conn.close()
