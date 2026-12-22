
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DB_PATH = BASE_DIR / "data" / "twiggy.db"


def get_connection():

    connection = sqlite3.connect(DB_PATH)

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")

    return connection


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