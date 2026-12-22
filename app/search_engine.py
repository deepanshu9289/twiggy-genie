
import json

from app.database import get_connection


def search_food(
    query="",
    city="",
    max_price=None,
    diet="",
    allergens=None,
    min_rating=0,
    jain_only=False,
    max_spice=5,
    sort_by="rating"
):

    allergens = allergens or []

    excluded_allergens = {
        item.strip().lower()
        for item in allergens
    }

    conn = get_connection()

    sql = """
        SELECT
            d.id AS dish_id,
            d.name AS dish_name,
            r.id AS restaurant_id,
            r.name AS restaurant,
            r.city,
            d.price,
            d.rating,
            r.rating AS restaurant_rating,
            d.veg_type AS diet,
            d.allergens,
            d.jain_friendly,
            d.spice_level,
            d.prep_minutes

        FROM dishes AS d

        JOIN restaurants AS r
            ON d.restaurant_id = r.id

        WHERE r.is_open = 1
    """

    params = []

    if query:
        sql += " AND instr(lower(d.name), lower(?)) > 0"
        params.append(query)

    if city:
        sql += " AND lower(r.city) = lower(?)"
        params.append(city)

    if max_price is not None:
        sql += " AND d.price <= ?"
        params.append(max_price)

    if diet:
        sql += " AND d.veg_type = ?"
        params.append(diet)

    if jain_only:
        sql += """
            AND d.jain_friendly = 1
            AND d.veg_type = 'veg'
        """

    sql += " AND d.rating >= ?"
    params.append(min_rating)

    sql += " AND d.spice_level <= ?"
    params.append(max_spice)

    if sort_by == "price":
        sql += """
            ORDER BY d.price ASC,
                     d.rating DESC,
                     d.id ASC
        """

    elif sort_by == "fastest":
        sql += """
            ORDER BY d.prep_minutes ASC,
                     d.id ASC
        """

    else:
        sql += """
            ORDER BY d.rating DESC,
                     d.price ASC,
                     d.id ASC
        """

    try:

        rows = conn.execute(
            sql, params
        ).fetchall()

        results = []

        for row in rows:

            food = dict(row)

            food["allergens"] = json.loads(
                food["allergens"]
            )

            food["jain_friendly"] = bool(
                food["jain_friendly"]
            )

            food_allergens = {
                item.lower()
                for item in food["allergens"]
            }

            if excluded_allergens.intersection(
                food_allergens
            ):
                continue

            results.append(food)

        return results

    finally:

        conn.close()
