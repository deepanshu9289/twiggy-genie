
from app.transaction_manager import (
    database_transaction
)


def create_agent_action_tables():

    with database_transaction(
        write=True
    ) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS
            agent_action_approvals (

                id TEXT PRIMARY KEY,

                user_id TEXT NOT NULL,

                conversation_id TEXT NOT NULL,

                proposal_turn_id TEXT NOT NULL UNIQUE,

                approval_turn_id TEXT UNIQUE,

                tool_name TEXT NOT NULL CHECK (
                    tool_name IN (
                        'add_to_cart',
                        'update_cart_quantity',
                        'remove_from_cart',
                        'clear_cart',
                        'replace_cart_item',
                        'preview_order',
                        'place_order',
                        'cancel_order'
                    )
                ),

                arguments_json TEXT NOT NULL CHECK (
                    length(arguments_json)
                        BETWEEN 2 AND 8192
                    AND json_valid(arguments_json)
                    AND json_type(arguments_json)
                        = 'object'
                ),

                approval_kind TEXT NOT NULL CHECK (
                    approval_kind IN (
                        'ACTION',
                        'ORDER',
                        'HIGH_VALUE_ORDER'
                    )
                ),

                proposal_text TEXT NOT NULL CHECK (
                    length(proposal_text)
                        BETWEEN 1 AND 16000
                ),

                cart_revision INTEGER CHECK (
                    cart_revision IS NULL
                    OR cart_revision >= 0
                ),

                state TEXT NOT NULL CHECK (
                    state IN (
                        'PENDING',
                        'CLAIMED',
                        'SUCCEEDED',
                        'FAILED',
                        'UNKNOWN',
                        'REJECTED',
                        'EXPIRED',
                        'SUPERSEDED'
                    )
                ),

                created_at INTEGER NOT NULL,

                expires_at INTEGER NOT NULL,

                claimed_at INTEGER,

                resolved_at INTEGER,

                CHECK (
                    expires_at > created_at
                ),

                CHECK (
                    (
                        state = 'PENDING'
                        AND approval_turn_id IS NULL
                        AND claimed_at IS NULL
                        AND resolved_at IS NULL
                    )
                    OR
                    (
                        state = 'CLAIMED'
                        AND approval_turn_id IS NOT NULL
                        AND claimed_at IS NOT NULL
                        AND resolved_at IS NULL
                    )
                    OR
                    (
                        state IN (
                            'SUCCEEDED',
                            'FAILED',
                            'UNKNOWN'
                        )
                        AND approval_turn_id IS NOT NULL
                        AND claimed_at IS NOT NULL
                        AND resolved_at IS NOT NULL
                    )
                    OR
                    (
                        state IN (
                            'REJECTED',
                            'EXPIRED',
                            'SUPERSEDED'
                        )
                        AND approval_turn_id IS NULL
                        AND claimed_at IS NULL
                        AND resolved_at IS NOT NULL
                    )
                ),

                CHECK (
                    (
                        tool_name = 'place_order'
                        AND approval_kind IN (
                            'ORDER',
                            'HIGH_VALUE_ORDER'
                        )
                    )
                    OR
                    (
                        tool_name != 'place_order'
                        AND approval_kind = 'ACTION'
                    )
                ),

                FOREIGN KEY (
                    conversation_id,
                    user_id
                )
                REFERENCES agent_conversations (
                    id,
                    user_id
                )
                ON DELETE CASCADE,

                FOREIGN KEY (
                    proposal_turn_id,
                    conversation_id,
                    user_id
                )
                REFERENCES agent_turns (
                    id,
                    conversation_id,
                    user_id
                )
                ON DELETE CASCADE,

                FOREIGN KEY (
                    approval_turn_id,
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
        """)

        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_agent_single_pending_approval

            ON agent_action_approvals (
                conversation_id
            )

            WHERE state = 'PENDING'
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_agent_approval_customer_state

            ON agent_action_approvals (
                user_id,
                conversation_id,
                state
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_agent_approval_expiration

            ON agent_action_approvals (
                expires_at
            )

            WHERE state = 'PENDING'
        """)


        conn.execute("""
            CREATE TABLE IF NOT EXISTS
            agent_action_dispatches (

                approval_id TEXT PRIMARY KEY,

                reserved_at INTEGER NOT NULL,

                FOREIGN KEY (approval_id)

                REFERENCES agent_action_approvals(id)

                ON DELETE CASCADE
            )
        """)
