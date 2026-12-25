
from app.transaction_manager import (
    database_transaction
)


# ==========================================
# AI CONVERSATION DATABASE SCHEMA
# ==========================================


SCHEMA = (

    """
    CREATE TABLE IF NOT EXISTS agent_conversations (

        id TEXT PRIMARY KEY NOT NULL,

        user_id TEXT NOT NULL,

        title TEXT NOT NULL
            DEFAULT 'New conversation'
            CHECK (
                length(title) BETWEEN 1 AND 120
            ),

        revision INTEGER NOT NULL DEFAULT 0
            CHECK (revision >= 0),

        created_at INTEGER NOT NULL,

        updated_at INTEGER NOT NULL,

        CHECK (
            updated_at >= created_at
        ),

        UNIQUE (
            id,
            user_id
        ),

        FOREIGN KEY (user_id)
            REFERENCES users(id)
            ON DELETE CASCADE
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS agent_turns (

        id TEXT PRIMARY KEY NOT NULL,

        conversation_id TEXT NOT NULL,

        user_id TEXT NOT NULL,

        client_request_id TEXT NOT NULL
            CHECK (
                length(client_request_id)
                BETWEEN 1 AND 128
            ),

        position INTEGER NOT NULL
            CHECK (position >= 1),

        status TEXT NOT NULL
            CHECK (
                status IN (
                    'RUNNING',
                    'COMPLETED',
                    'FAILED'
                )
            ),

        user_text TEXT NOT NULL
            CHECK (
                length(trim(user_text))
                BETWEEN 1 AND 4000
            ),

        assistant_text TEXT
            CHECK (
                assistant_text IS NULL
                OR length(assistant_text) <= 16000
            ),

        failure_code TEXT
            CHECK (
                failure_code IS NULL
                OR length(failure_code)
                BETWEEN 1 AND 64
            ),

        provider TEXT,

        model TEXT,

        input_tokens INTEGER NOT NULL DEFAULT 0
            CHECK (input_tokens >= 0),

        output_tokens INTEGER NOT NULL DEFAULT 0
            CHECK (output_tokens >= 0),

        latency_ms INTEGER
            CHECK (
                latency_ms IS NULL
                OR latency_ms >= 0
            ),

        created_at INTEGER NOT NULL,

        finished_at INTEGER,

        lease_expires_at INTEGER,

        CHECK (
            finished_at IS NULL
            OR finished_at >= created_at
        ),

        CHECK (
            lease_expires_at IS NULL
            OR lease_expires_at > created_at
        ),

        CHECK (

            (
                status = 'RUNNING'

                AND assistant_text IS NULL

                AND failure_code IS NULL

                AND finished_at IS NULL

                AND lease_expires_at IS NOT NULL
            )

            OR

            (
                status = 'COMPLETED'

                AND assistant_text IS NOT NULL

                AND length(trim(assistant_text)) > 0

                AND failure_code IS NULL

                AND finished_at IS NOT NULL

                AND lease_expires_at IS NULL
            )

            OR

            (
                status = 'FAILED'

                AND assistant_text IS NULL

                AND failure_code IS NOT NULL

                AND finished_at IS NOT NULL

                AND lease_expires_at IS NULL
            )
        ),

        UNIQUE (
            conversation_id,
            position
        ),

        UNIQUE (
            conversation_id,
            client_request_id
        ),

        UNIQUE (
            id,
            conversation_id,
            user_id
        ),

        FOREIGN KEY (
            conversation_id,
            user_id
        )

        REFERENCES agent_conversations (
            id,
            user_id
        )

        ON DELETE CASCADE
    )
    """,

    """
    CREATE TABLE IF NOT EXISTS agent_tool_events (

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        turn_id TEXT NOT NULL,

        conversation_id TEXT NOT NULL,

        user_id TEXT NOT NULL,

        sequence INTEGER NOT NULL
            CHECK (sequence >= 1),

        tool_name TEXT NOT NULL
            CHECK (
                length(tool_name)
                BETWEEN 1 AND 128
            ),

        event_type TEXT NOT NULL
            CHECK (
                event_type IN (
                    'STARTED',
                    'SUCCEEDED',
                    'FAILED',
                    'BLOCKED'
                )
            ),

        public_summary TEXT NOT NULL
            CHECK (
                length(public_summary)
                BETWEEN 1 AND 1000
            ),

        result_json TEXT
            CHECK (

                result_json IS NULL

                OR (

                    length(result_json) <= 65536

                    AND json_valid(result_json)
                )
            ),

        duration_ms INTEGER
            CHECK (
                duration_ms IS NULL
                OR duration_ms >= 0
            ),

        created_at INTEGER NOT NULL,

        UNIQUE (
            turn_id,
            sequence
        ),

        FOREIGN KEY (
            turn_id,
            conversation_id,
            user_id
        )

        REFERENCES agent_turns (
            id,
            conversation_id,
            user_id
        )

        ON DELETE CASCADE
    )
    """,

    # ======================================
    # CONVERSATION LOOKUP INDEXES
    # ======================================

    """
    CREATE INDEX IF NOT EXISTS
        idx_agent_conversations_user

    ON agent_conversations (
        user_id,
        updated_at DESC
    )
    """,

    """
    CREATE INDEX IF NOT EXISTS
        idx_agent_turns_conversation

    ON agent_turns (
        conversation_id,
        position
    )
    """,

    """
    CREATE INDEX IF NOT EXISTS
        idx_agent_turns_user

    ON agent_turns (
        user_id,
        created_at DESC
    )
    """,

    # ======================================
    # CONCURRENT TURN PROTECTION
    # ======================================

    """
    CREATE UNIQUE INDEX IF NOT EXISTS
        idx_agent_one_running_turn

    ON agent_turns (
        conversation_id
    )

    WHERE status = 'RUNNING'
    """,

    """
    CREATE INDEX IF NOT EXISTS
        idx_agent_running_turn_leases

    ON agent_turns (
        lease_expires_at
    )

    WHERE status = 'RUNNING'
    """,

    # ======================================
    # TOOL EVENT LOOKUP INDEX
    # ======================================

    """
    CREATE INDEX IF NOT EXISTS
        idx_agent_tool_events_turn

    ON agent_tool_events (
        turn_id,
        sequence
    )
    """

)


# ==========================================
# TRANSACTIONAL DATABASE INITIALIZATION
# ==========================================


def create_conversation_tables():

    with database_transaction(
        write=True
    ) as conn:

        for statement in SCHEMA:

            conn.execute(statement)


# ==========================================
# DIRECT DATABASE MIGRATION ENTRY POINT
# ==========================================


if __name__ == "__main__":

    create_conversation_tables()

    print(
        "AI conversation tables created successfully."
    )

    print(
        "AI conversation indexes created successfully."
    )
