
import time
import unittest

from concurrent.futures import ThreadPoolExecutor

from app.transaction_manager import (
    database_transaction
)

from app.conversation_database import (
    create_conversation_tables
)

from app.conversation_service import (
    create_conversation,
    get_conversation,
    list_conversations,
    get_conversation_history,
    rename_conversation,
    delete_conversation,
    begin_turn,
    complete_turn,
    fail_turn,
    renew_turn_lease,
    recover_expired_turn,
    get_running_turn,
    ConversationValidationError,
    ConversationNotFoundError,
    ConversationConflictError,
    ConversationLeaseError
)

from app.agent_tool_activity import (
    start_tool_event,
    finish_tool_event,
    block_tool_event,
    list_tool_events
)

from test_order_preview import (
    OrderPreviewFixture
)


class TestConversationService(
    OrderPreviewFixture,
    unittest.TestCase
):

    # ======================================
    # ISOLATED TEST SETUP
    # ======================================

    def setUp(self):

        super().setUp()

        create_conversation_tables()

        conversation = create_conversation(
            self.user_id,
            "Test conversation"
        )

        self.conversation_id = conversation["id"]

    def begin_test_turn(
        self,
        request_id="request-1",
        text="Find vegetarian food"
    ):

        return begin_turn(
            self.user_id,
            self.conversation_id,
            text,
            request_id
        )["turn"]

    def complete_test_turn(
        self,
        turn,
        text="I found suitable vegetarian dishes."
    ):

        return complete_turn(
            self.user_id,
            self.conversation_id,
            turn["id"],
            text,
            "gemini",
            "test-model",
            input_tokens=100,
            output_tokens=50,
            latency_ms=250
        )

    def expire_turn(self, turn_id):

        now = int(time.time())

        with database_transaction(
            write=True
        ) as conn:

            conn.execute(
                """
                UPDATE agent_turns

                SET created_at = ?,
                    lease_expires_at = ?

                WHERE id = ?
                AND user_id = ?
                """,
                (
                    now - 120,
                    now - 1,
                    turn_id,
                    self.user_id
                )
            )

    # ======================================
    # DATABASE SCHEMA
    # ======================================

    def test_01_schema_initialization(self):

        create_conversation_tables()

        with database_transaction() as conn:

            tables = {

                row["name"]

                for row in conn.execute(
                    """
                    SELECT name
                    FROM sqlite_master
                    WHERE type = 'table'
                    """
                )
            }

            self.assertTrue({

                "agent_conversations",
                "agent_turns",
                "agent_tool_events"

            }.issubset(tables))

            violations = conn.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            self.assertEqual(
                violations,
                []
            )

    # ======================================
    # CONVERSATION MANAGEMENT
    # ======================================

    def test_02_create_and_retrieve(self):

        conversation = get_conversation(
            self.user_id,
            self.conversation_id
        )

        self.assertEqual(
            conversation["title"],
            "Test conversation"
        )

        self.assertEqual(
            conversation["revision"],
            0
        )

    def test_03_list_customer_isolation(self):

        conversations = list_conversations(
            self.user_id
        )

        self.assertIn(
            self.conversation_id,
            [
                item["id"]
                for item in conversations
            ]
        )

        other_conversations = (
            list_conversations(
                self.other_user_id
            )
        )

        self.assertNotIn(
            self.conversation_id,
            [
                item["id"]
                for item in other_conversations
            ]
        )

    def test_04_cross_customer_access_rejected(self):

        operations = (

            (
                get_conversation,
                (
                    self.other_user_id,
                    self.conversation_id
                )
            ),

            (
                get_conversation_history,
                (
                    self.other_user_id,
                    self.conversation_id
                )
            ),

            (
                rename_conversation,
                (
                    self.other_user_id,
                    self.conversation_id,
                    "Unauthorized"
                )
            ),

            (
                delete_conversation,
                (
                    self.other_user_id,
                    self.conversation_id
                )
            )
        )

        for operation, arguments in operations:

            with self.subTest(
                operation=operation.__name__
            ):

                with self.assertRaises(
                    ConversationNotFoundError
                ):

                    operation(*arguments)

    def test_05_invalid_inputs_rejected(self):

        invalid_titles = (
            "",
            "   ",
            "A" * 121,
            None,
            123
        )

        for title in invalid_titles:

            with self.subTest(title=title):

                with self.assertRaises(
                    ConversationValidationError
                ):

                    create_conversation(
                        self.user_id,
                        title
                    )

        with self.assertRaises(
            ConversationValidationError
        ):

            self.begin_test_turn(
                text="A" * 4001
            )

        with self.assertRaises(
            ConversationValidationError
        ):

            self.begin_test_turn(
                request_id="invalid request id"
            )

    # ======================================
    # TURN CREATION AND IDEMPOTENCY
    # ======================================

    def test_06_begin_turn_updates_revision(self):

        turn = self.begin_test_turn()

        self.assertEqual(
            turn["status"],
            "RUNNING"
        )

        self.assertEqual(
            turn["position"],
            1
        )

        conversation = get_conversation(
            self.user_id,
            self.conversation_id
        )

        self.assertEqual(
            conversation["revision"],
            1
        )

    def test_07_duplicate_request_is_idempotent(self):

        original = self.begin_test_turn()

        repeated = begin_turn(
            self.user_id,
            self.conversation_id,
            "Find vegetarian food",
            "request-1"
        )

        self.assertFalse(
            repeated["created"]
        )

        self.assertEqual(
            original["id"],
            repeated["turn"]["id"]
        )

    def test_08_request_id_message_conflict(self):

        self.begin_test_turn()

        with self.assertRaises(
            ConversationConflictError
        ):

            self.begin_test_turn(
                text="Find nonvegetarian food"
            )

    def test_09_parallel_turn_rejected(self):

        self.begin_test_turn()

        with self.assertRaises(
            ConversationConflictError
        ):

            self.begin_test_turn(
                request_id="request-2"
            )

    def test_10_concurrent_turn_creation(self):

        def attempt(request_id):

            try:

                result = begin_turn(
                    self.user_id,
                    self.conversation_id,
                    "Find food",
                    request_id
                )

                return (
                    "created"
                    if result["created"]
                    else "duplicate"
                )

            except ConversationConflictError:

                return "conflict"

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            results = list(
                executor.map(
                    attempt,
                    [
                        "concurrent-1",
                        "concurrent-2"
                    ]
                )
            )

        self.assertCountEqual(
            results,
            [
                "created",
                "conflict"
            ]
        )

    # ======================================
    # TURN COMPLETION AND HISTORY
    # ======================================

    def test_11_ordered_conversation_history(self):

        first = self.begin_test_turn()

        completed = self.complete_test_turn(
            first
        )

        self.assertEqual(
            completed["status"],
            "COMPLETED"
        )

        self.assertEqual(
            completed["input_tokens"],
            100
        )

        self.assertEqual(
            completed["output_tokens"],
            50
        )

        second = self.begin_test_turn(
            request_id="request-2",
            text="Show cheaper options"
        )

        self.complete_test_turn(second)

        history = get_conversation_history(
            self.user_id,
            self.conversation_id
        )

        self.assertEqual(
            [
                turn["position"]
                for turn in history["turns"]
            ],
            [1, 2]
        )

    def test_12_completed_request_not_reexecuted(self):

        turn = self.begin_test_turn()

        self.complete_test_turn(turn)

        repeated = begin_turn(
            self.user_id,
            self.conversation_id,
            "Find vegetarian food",
            "request-1"
        )

        self.assertFalse(
            repeated["created"]
        )

        self.assertEqual(
            repeated["turn"]["status"],
            "COMPLETED"
        )

    def test_13_failed_turn_releases_conversation(self):

        turn = self.begin_test_turn()

        failed = fail_turn(
            self.user_id,
            self.conversation_id,
            turn["id"],
            "MODEL_UNAVAILABLE"
        )

        self.assertEqual(
            failed["status"],
            "FAILED"
        )

        self.assertIsNone(
            failed["lease_expires_at"]
        )

        second = self.begin_test_turn(
            request_id="request-2"
        )

        self.assertEqual(
            second["position"],
            2
        )

    # ======================================
    # LEASE AND RECOVERY
    # ======================================

    def test_14_renew_turn_lease(self):

        original = self.begin_test_turn()

        renewed = renew_turn_lease(
            self.user_id,
            self.conversation_id,
            original["id"],
            lease_seconds=600
        )

        self.assertGreater(
            renewed["lease_expires_at"],
            original["lease_expires_at"]
        )

    def test_15_active_turn_recovery_rejected(self):

        turn = self.begin_test_turn()

        with self.assertRaises(
            ConversationConflictError
        ):

            recover_expired_turn(
                self.user_id,
                self.conversation_id,
                turn["id"]
            )

    def test_16_expired_turn_recovery(self):

        turn = self.begin_test_turn()

        self.expire_turn(turn["id"])

        with self.assertRaises(
            ConversationLeaseError
        ):

            get_running_turn(
                self.user_id,
                self.conversation_id,
                turn["id"]
            )

        recovered = recover_expired_turn(
            self.user_id,
            self.conversation_id,
            turn["id"]
        )

        self.assertEqual(
            recovered["status"],
            "FAILED"
        )

        self.assertEqual(
            recovered["failure_code"],
            "TURN_LEASE_EXPIRED"
        )

    # ======================================
    # CONVERSATION DELETION
    # ======================================

    def test_17_active_conversation_delete_blocked(self):

        self.begin_test_turn()

        with self.assertRaises(
            ConversationConflictError
        ):

            delete_conversation(
                self.user_id,
                self.conversation_id
            )

    def test_18_conversation_delete_cascades(self):

        turn = self.begin_test_turn()

        event = start_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            "view_cart"
        )

        finish_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            event["id"],
            True,
            result={
                "total_quantity": 0
            }
        )

        self.complete_test_turn(turn)

        deleted = delete_conversation(
            self.user_id,
            self.conversation_id
        )

        self.assertTrue(
            deleted["deleted"]
        )

        with database_transaction() as conn:

            for table in (
                "agent_turns",
                "agent_tool_events"
            ):

                count = conn.execute(
                    f"""
                    SELECT COUNT(*)
                    FROM {table}
                    WHERE conversation_id = ?
                    """,
                    (self.conversation_id,)
                ).fetchone()[0]

                self.assertEqual(count, 0)

    # ======================================
    # TOOL ACTIVITY AND REDACTION
    # ======================================

    def test_19_tool_activity_redaction(self):

        turn = self.begin_test_turn()

        event = start_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            "preview_order"
        )

        completed = finish_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            event["id"],
            True,
            result={
                "confirmation_id": "private-confirmation",
                "api_key": "private-key",
                "token": "private-token",
                "total_price": 200,
                "items": [
                    {
                        "dish_id": "D1",
                        "dish_name": "Paneer Rice",
                        "price": 100,
                        "delivery_address": {
                            "phone": "private-phone"
                        }
                    }
                ]
            },
            duration_ms=25
        )

        self.assertEqual(
            completed["event_type"],
            "SUCCEEDED"
        )

        result = completed["result"]

        self.assertEqual(
            result["total_price"],
            200
        )

        self.assertNotIn(
            "confirmation_id",
            result
        )

        self.assertNotIn(
            "api_key",
            result
        )

        self.assertNotIn(
            "token",
            result
        )

        self.assertNotIn(
            "delivery_address",
            result["items"][0]
        )

    def test_20_overlapping_tool_rejected(self):

        turn = self.begin_test_turn()

        start_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            "view_cart"
        )

        with self.assertRaises(
            ConversationConflictError
        ):

            start_tool_event(
                self.user_id,
                self.conversation_id,
                turn["id"],
                "add_to_cart"
            )

    def test_21_duplicate_tool_completion_rejected(self):

        turn = self.begin_test_turn()

        event = start_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            "view_cart"
        )

        arguments = (
            self.user_id,
            self.conversation_id,
            turn["id"],
            event["id"],
            True
        )

        finish_tool_event(
            *arguments
        )

        with self.assertRaises(
            ConversationConflictError
        ):

            finish_tool_event(
                *arguments
            )

    def test_22_blocked_tool_recorded(self):

        turn = self.begin_test_turn()

        blocked = block_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            "place_order"
        )

        self.assertEqual(
            blocked["event_type"],
            "BLOCKED"
        )

        self.assertIsNone(
            blocked["result"]
        )

        completed = self.complete_test_turn(
            turn,
            "Please confirm your order."
        )

        self.assertEqual(
            completed["status"],
            "COMPLETED"
        )

    def test_23_cross_customer_tool_access_rejected(self):

        turn = self.begin_test_turn()

        with self.assertRaises(
            ConversationNotFoundError
        ):

            start_tool_event(
                self.other_user_id,
                self.conversation_id,
                turn["id"],
                "view_cart"
            )

        with self.assertRaises(
            ConversationNotFoundError
        ):

            list_tool_events(
                self.other_user_id,
                self.conversation_id,
                turn["id"]
            )

    # ======================================
    # UNCERTAIN COMMERCE OPERATIONS
    # ======================================

    def test_24_unresolved_tool_blocks_recovery(self):

        turn = self.begin_test_turn()

        start_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            "place_order"
        )

        with self.assertRaises(
            ConversationConflictError
        ):

            self.complete_test_turn(turn)

        self.expire_turn(turn["id"])

        with self.assertRaises(
            ConversationConflictError
        ):

            recover_expired_turn(
                self.user_id,
                self.conversation_id,
                turn["id"]
            )

    def test_25_late_tool_result_can_be_resolved(self):

        turn = self.begin_test_turn()

        event = start_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            "view_cart"
        )

        self.expire_turn(turn["id"])

        with self.assertRaises(
            ConversationLeaseError
        ):

            start_tool_event(
                self.user_id,
                self.conversation_id,
                turn["id"],
                "add_to_cart"
            )

        finish_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            event["id"],
            True,
            result={
                "total_quantity": 0
            }
        )

        recovered = recover_expired_turn(
            self.user_id,
            self.conversation_id,
            turn["id"]
        )

        self.assertEqual(
            recovered["status"],
            "FAILED"
        )

    def test_26_invalid_tool_rejected(self):

        turn = self.begin_test_turn()

        with self.assertRaises(
            ConversationValidationError
        ):

            start_tool_event(
                self.user_id,
                self.conversation_id,
                turn["id"],
                "unauthorized_tool"
            )

        event = start_tool_event(
            self.user_id,
            self.conversation_id,
            turn["id"],
            "view_cart"
        )

        with self.assertRaises(
            ConversationValidationError
        ):

            finish_tool_event(
                self.user_id,
                self.conversation_id,
                turn["id"],
                event["id"],
                "true"
            )


if __name__ == "__main__":

    unittest.main(verbosity=2)
