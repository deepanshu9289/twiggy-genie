from app.agent_action_database import (
    create_agent_action_tables
)
from app.conversation_database import (
    create_conversation_tables
)
from app.order_database import create_cart_order_tables
import json

from app.database import (
    create_tables,
    create_users_table,
    create_customer_profile_tables,
    get_connection
)
from app.data_loader import load_restaurants, load_dishes


def seed_database():

    create_tables()
    create_users_table()
    create_customer_profile_tables()
    create_cart_order_tables()
    create_conversation_tables()
    create_agent_action_tables()

    restaurants = load_restaurants()
    dishes = load_dishes()

    conn = get_connection()

    try:

        with conn:

            for r in restaurants:

                conn.execute("""
                    INSERT INTO restaurants (
                        id, name, city, cuisine,
                        description, lat, lng,
                        rating, open_hours,
                        is_open, price_band
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO NOTHING
                """, (
                    r["id"],
                    r["name"],
                    r["city"],
                    json.dumps(r["cuisine"]),
                    r["description"],
                    r["lat"],
                    r["lng"],
                    r["rating"],
                    json.dumps(r["open_hours"]),
                    int(r["is_open"]),
                    r["price_band"]
                ))

            for d in dishes:

                conn.execute("""
                    INSERT INTO dishes (
                        id, restaurant_id, name,
                        veg_type, jain_friendly,
                        spice_level, allergens,
                        price, prep_minutes, rating
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO NOTHING
                """, (
                    d["id"],
                    d["restaurant_id"],
                    d["name"],
                    d["veg_type"],
                    int(d["jain_friendly"]),
                    d["spice_level"],
                    json.dumps(d["allergens"]),
                    d["price"],
                    d["prep_minutes"],
                    d["rating"]
                ))

        restaurant_count = conn.execute(
            "SELECT COUNT(*) FROM restaurants"
        ).fetchone()[0]

        dish_count = conn.execute(
            "SELECT COUNT(*) FROM dishes"
        ).fetchone()[0]

        errors = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print("\nDATABASE VALIDATION")
        print("-" * 40)
        print("Total Restaurants:", restaurant_count)
        print("Total Dishes:", dish_count)
        print("Foreign Key Errors:", len(errors))

        if (
            restaurant_count == 120
            and dish_count == 3000
            and not errors
        ):
            print("Database validation: PASSED")
        else:
            print("Database validation: FAILED")

    finally:

        conn.close()


if __name__ == "__main__":
    seed_database()
