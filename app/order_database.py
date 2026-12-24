
from app.transaction_manager import database_transaction


SCHEMA = (

    """
    CREATE TABLE IF NOT EXISTS carts (

        user_id TEXT PRIMARY KEY NOT NULL
            REFERENCES users(id)
            ON DELETE CASCADE,

        revision INTEGER NOT NULL DEFAULT 0
            CHECK (
                typeof(revision) = 'integer'
                AND revision >= 0
            ),

        updated_at TEXT NOT NULL
            DEFAULT CURRENT_TIMESTAMP
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS cart_items (

        user_id TEXT NOT NULL
            REFERENCES carts(user_id)
            ON DELETE CASCADE,

        dish_id TEXT NOT NULL
            REFERENCES dishes(id),

        quantity INTEGER NOT NULL
            CHECK (
                typeof(quantity) = 'integer'
                AND quantity BETWEEN 1 AND 99
            ),

        PRIMARY KEY (user_id, dish_id)
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS order_confirmations (

        id TEXT PRIMARY KEY NOT NULL,

        user_id TEXT NOT NULL
            REFERENCES users(id)
            ON DELETE CASCADE,

        cart_revision INTEGER NOT NULL
            CHECK (cart_revision >= 0),

        snapshot_json TEXT NOT NULL
            CHECK (length(snapshot_json) > 0),

        total_price INTEGER NOT NULL
            CHECK (
                typeof(total_price) = 'integer'
                AND total_price >= 0
            ),

        created_at INTEGER NOT NULL,

        expires_at INTEGER NOT NULL
            CHECK (expires_at > created_at),

        used_at INTEGER CHECK (
            used_at IS NULL OR
            (
                used_at >= created_at
                AND used_at < expires_at
            )
        ),

        UNIQUE (id, user_id)
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS orders (

        id TEXT PRIMARY KEY NOT NULL,

        user_id TEXT NOT NULL
            REFERENCES users(id)
            ON DELETE CASCADE,

        confirmation_id TEXT NOT NULL UNIQUE,

        status TEXT NOT NULL DEFAULT 'PLACED'
            CHECK (
                status IN (
                    'PLACED',
                    'ACCEPTED',
                    'PREPARING',
                    'OUT_FOR_DELIVERY',
                    'DELIVERED',
                    'CANCELLED'
                )
            ),

        total_price INTEGER NOT NULL
            CHECK (
                typeof(total_price) = 'integer'
                AND total_price >= 0
            ),

        delivery_snapshot_json TEXT NOT NULL,

        created_at TEXT NOT NULL
            DEFAULT CURRENT_TIMESTAMP,

        updated_at TEXT NOT NULL
            DEFAULT CURRENT_TIMESTAMP,

        FOREIGN KEY (confirmation_id, user_id)
            REFERENCES order_confirmations(
                id, user_id
            )
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS order_items (

        order_id TEXT NOT NULL
            REFERENCES orders(id)
            ON DELETE CASCADE,

        dish_id TEXT NOT NULL
            REFERENCES dishes(id),

        restaurant_id TEXT NOT NULL
            REFERENCES restaurants(id),

        dish_name TEXT NOT NULL,

        restaurant_name TEXT NOT NULL,

        quantity INTEGER NOT NULL
            CHECK (
                typeof(quantity) = 'integer'
                AND quantity BETWEEN 1 AND 99
            ),

        unit_price INTEGER NOT NULL
            CHECK (
                typeof(unit_price) = 'integer'
                AND unit_price >= 0
            ),

        PRIMARY KEY (order_id, dish_id)
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS order_status_events (

        id INTEGER PRIMARY KEY,

        order_id TEXT NOT NULL
            REFERENCES orders(id)
            ON DELETE CASCADE,

        status TEXT NOT NULL CHECK (
            status IN (
                'PLACED',
                'ACCEPTED',
                'PREPARING',
                'OUT_FOR_DELIVERY',
                'DELIVERED',
                'CANCELLED'
            )
        ),

        created_at TEXT NOT NULL
            DEFAULT CURRENT_TIMESTAMP
    )
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_orders_user_created

        ON orders(user_id, created_at)
    """,

    """
    CREATE INDEX IF NOT EXISTS
        idx_order_confirmations_user

        ON order_confirmations(user_id, expires_at)
    """,

    """
    CREATE INDEX IF NOT EXISTS
        idx_order_status_events_order

        ON order_status_events(order_id, id)
    """,

    """
    CREATE TRIGGER IF NOT EXISTS trg_cart_item_insert

    AFTER INSERT ON cart_items

    BEGIN

        UPDATE carts

        SET revision = revision + 1,
            updated_at = CURRENT_TIMESTAMP

        WHERE user_id = NEW.user_id;

    END
    """,

    """
    CREATE TRIGGER IF NOT EXISTS trg_cart_item_update

    AFTER UPDATE ON cart_items

    BEGIN

        UPDATE carts

        SET revision = revision + 1,
            updated_at = CURRENT_TIMESTAMP

        WHERE user_id IN (
            OLD.user_id,
            NEW.user_id
        );

    END
    """,

    """
    CREATE TRIGGER IF NOT EXISTS trg_cart_item_delete

    AFTER DELETE ON cart_items

    BEGIN

        UPDATE carts

        SET revision = revision + 1,
            updated_at = CURRENT_TIMESTAMP

        WHERE user_id = OLD.user_id;

    END
    """
)


# ==========================================
# EVALUATION CUSTOMER DATABASE
# ==========================================


SCHEMA = SCHEMA + (

    """
    CREATE TABLE IF NOT EXISTS evaluation_customers (

        user_id TEXT PRIMARY KEY NOT NULL
            REFERENCES users(id)
            ON DELETE CASCADE,

        diet_mode TEXT NOT NULL
            CHECK (
                diet_mode IN (
                    'veg',
                    'jain',
                    'eggetarian',
                    'nonveg'
                )
            ),

        requester_hash TEXT NOT NULL,

        created_at INTEGER NOT NULL
            CHECK (
                typeof(created_at) = 'integer'
            )
    )
    """,

    """
    CREATE INDEX IF NOT EXISTS
        idx_evaluation_requester_created

        ON evaluation_customers(
            requester_hash,
            created_at
        )
    """,

    """
    CREATE INDEX IF NOT EXISTS
        idx_evaluation_created

        ON evaluation_customers(
            created_at
        )
    """
)


def create_cart_order_tables():

    with database_transaction(write=True) as conn:

        required_tables = (
            "users",
            "restaurants",
            "dishes",
            "customer_profiles",
            "customer_addresses"
        )

        for table in required_tables:

            exists = conn.execute(
                """
                SELECT 1
                FROM sqlite_master
                WHERE type = 'table'
                AND name = ?
                """,
                (table,)
            ).fetchone()

            if exists is None:

                raise RuntimeError(
                    f"Missing prerequisite table: {table}"
                )

        for statement in SCHEMA:

            conn.execute(statement)

        errors = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if errors:

            raise RuntimeError(
                "Database foreign key integrity check failed."
            )


if __name__ == "__main__":

    create_cart_order_tables()

    print(
        "Cart and order database schema "
        "initialized successfully."
    )
