
import os
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DB_PATH = Path(os.environ["TWIGGY_DB_PATH"]).expanduser().resolve() if os.environ.get("TWIGGY_DB_PATH") else BASE_DIR / "data" / "twiggy.db"


def get_connection():

    conn = sqlite3.connect(
        DB_PATH,
        timeout=15.0
    )

    try:

        conn.row_factory = sqlite3.Row

        conn.execute(
            "PRAGMA foreign_keys = ON"
        )

        conn.execute(
            "PRAGMA busy_timeout = 15000"
        )

        return conn

    except BaseException:

        conn.close()

        raise


def create_tables():

    conn = get_connection()

    try:

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS restaurants (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                city TEXT NOT NULL,
                cuisine TEXT,
                description TEXT,
                lat REAL,
                lng REAL,
                rating REAL,
                open_hours TEXT,
                is_open INTEGER NOT NULL,
                price_band INTEGER
            );

            CREATE TABLE IF NOT EXISTS dishes (
                id TEXT PRIMARY KEY,
                restaurant_id TEXT NOT NULL,
                name TEXT NOT NULL,
                veg_type TEXT NOT NULL,
                jain_friendly INTEGER NOT NULL,
                spice_level INTEGER,
                allergens TEXT NOT NULL,
                price INTEGER NOT NULL,
                prep_minutes INTEGER,
                rating REAL,

                FOREIGN KEY (restaurant_id)
                    REFERENCES restaurants(id)
            );

            CREATE INDEX IF NOT EXISTS idx_city
                ON restaurants(city);

            CREATE INDEX IF NOT EXISTS idx_dish_restaurant
                ON dishes(restaurant_id);

            CREATE INDEX IF NOT EXISTS idx_dish_price
                ON dishes(price);

            CREATE INDEX IF NOT EXISTS idx_dish_diet
                ON dishes(veg_type);
        """)

        conn.commit()

        print("Database tables created successfully.")

    finally:

        conn.close()


if __name__ == "__main__":
    create_tables()
def create_users_table():
    conn = get_connection()

    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY NOT NULL,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1
                    CHECK (is_active IN (0, 1)),
                created_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.commit()

        print("Users table created successfully.")

    finally:
        conn.close()

def create_customer_profile_tables():

    conn = get_connection()

    try:

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS customer_profiles (

                user_id TEXT PRIMARY KEY NOT NULL,

                preferred_city TEXT NOT NULL DEFAULT '',

                diet TEXT NOT NULL DEFAULT ''
                    CHECK (diet IN ('', 'veg', 'nonveg', 'egg')),

                allergens TEXT NOT NULL DEFAULT '[]',

                disliked_ingredients TEXT NOT NULL DEFAULT '[]',

                jain_only INTEGER NOT NULL DEFAULT 0
                    CHECK (jain_only IN (0, 1)),

                max_spice INTEGER NOT NULL DEFAULT 5
                    CHECK (max_spice BETWEEN 0 AND 5),

                preferred_budget REAL
                    CHECK (preferred_budget > 0),

                min_rating REAL NOT NULL DEFAULT 0
                    CHECK (min_rating BETWEEN 0 AND 5),

                preferred_platform TEXT NOT NULL DEFAULT '',

                created_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                updated_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE

            )
            """
        )


        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS customer_addresses (

                id TEXT PRIMARY KEY NOT NULL,

                user_id TEXT NOT NULL,

                label TEXT NOT NULL,

                recipient_name TEXT NOT NULL,

                phone TEXT NOT NULL,

                address_line1 TEXT NOT NULL,

                address_line2 TEXT NOT NULL DEFAULT '',

                landmark TEXT NOT NULL DEFAULT '',

                city TEXT NOT NULL,

                state TEXT NOT NULL,

                postal_code TEXT NOT NULL,

                latitude REAL NOT NULL
                    CHECK (latitude BETWEEN -90 AND 90),

                longitude REAL NOT NULL
                    CHECK (longitude BETWEEN -180 AND 180),

                is_default INTEGER NOT NULL DEFAULT 0
                    CHECK (is_default IN (0, 1)),

                created_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                updated_at TEXT NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE

            )
            """
        )


        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS
            idx_customer_addresses_user_id

            ON customer_addresses(user_id)
            """
        )


        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_customer_default_address

            ON customer_addresses(user_id)

            WHERE is_default = 1
            """
        )


        conn.commit()

        print("Customer profiles table created successfully.")

        print("Customer addresses table created successfully.")

        print("Customer profile indexes created successfully.")


    except Exception:

        conn.rollback()

        raise


    finally:

        conn.close()