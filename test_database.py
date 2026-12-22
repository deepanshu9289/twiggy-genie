
from app.database import get_connection


def test_database():

    conn = get_connection()

    try:

        print("\nRESTAURANTS BY CITY")
        print("-" * 40)

        rows = conn.execute("""
            SELECT city, COUNT(*) AS total
            FROM restaurants
            GROUP BY city
            ORDER BY city
        """).fetchall()

        for row in rows:
            print(row["city"], "-", row["total"])

        print("\nTOP 5 VEGETARIAN DISHES")
        print("-" * 40)

        rows = conn.execute("""
            SELECT name, price, rating
            FROM dishes
            WHERE veg_type = 'veg'
            ORDER BY rating DESC, price ASC
            LIMIT 5
        """).fetchall()

        for row in rows:
            print(
                row["name"],
                "| Rs.", row["price"],
                "| Rating:", row["rating"]
            )

        print("\nDATABASE CONNECTION SUCCESSFUL")

    finally:
        conn.close()


if __name__ == "__main__":
    test_database()
