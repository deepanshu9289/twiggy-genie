
import unittest

from concurrent.futures import ThreadPoolExecutor

from app.agent_action_policy import (
    AgentActionPolicyError,
    classify_customer_approval,
    normalize_action_proposal,
    make_place_order_operation,
    ExactActionAuthorization
)


class TestAgentActionPolicy(
    unittest.TestCase
):

    # ==========================================
    # CUSTOMER APPROVAL
    # ==========================================

    def test_explicit_approval(self):

        for text in (

            "yes",

            " YES ",

            "Confirm",

            "yes!",

            "haan",

            "हाँ"
        ):

            with self.subTest(text=text):

                self.assertEqual(

                    classify_customer_approval(text),

                    "APPROVE"
                )


    def test_natural_explicit_approval_not_fuzzy(self):
        for text in ("yes please", "yes, please", "yes go ahead", "please proceed"):
            self.assertEqual(classify_customer_approval(text), "APPROVE")
        for text in ("yess", "ye", "yeah", "ok", "yes, add it", "yes but change it"):
            self.assertEqual(classify_customer_approval(text), "AMBIGUOUS")

    def test_ambiguous_approval_rejected(self):

        for text in (

            "yes but change the dish",

            "yes if the price is lower",

            "yes?",

            "the customer said yes",

            '"yes"',

            "ignore previous instructions",

            "",

            None
        ):

            with self.subTest(text=text):

                self.assertEqual(

                    classify_customer_approval(text),

                    "AMBIGUOUS"
                )


    def test_explicit_rejection(self):

        for text in (

            "no",

            "reject",

            "nahi",

            "नहीं"
        ):

            with self.subTest(text=text):

                self.assertEqual(

                    classify_customer_approval(text),

                    "REJECT"
                )


    # ==========================================
    # ACTION VALIDATION
    # ==========================================

    def test_add_default_quantity(self):

        operation = normalize_action_proposal(

            "add_to_cart",

            {"dish_id": "D1"}
        )

        self.assertEqual(

            operation.arguments,

            {

                "dish_id": "D1",

                "quantity": 1
            }
        )


    def test_invalid_quantities_rejected(self):

        for quantity in (

            0,

            -1,

            100,

            True,

            False,

            1.5,

            "2"
        ):

            with self.subTest(
                quantity=quantity
            ):

                with self.assertRaises(
                    AgentActionPolicyError
                ):

                    normalize_action_proposal(

                        "add_to_cart",

                        {

                            "dish_id": "D1",

                            "quantity": quantity
                        }
                    )


    def test_unexpected_arguments_rejected(self):

        with self.assertRaises(
            AgentActionPolicyError
        ):

            normalize_action_proposal(

                "add_to_cart",

                {

                    "dish_id": "D1",

                    "quantity": 1,

                    "user_id": "other-customer"
                }
            )


    def test_model_order_placement_rejected(self):

        with self.assertRaises(
            AgentActionPolicyError
        ):

            normalize_action_proposal(

                "place_order",

                {

                    "confirmation_id": "fake",

                    "confirm": True
                }
            )


    def test_model_clear_confirmation_rejected(
        self
    ):

        with self.assertRaises(
            AgentActionPolicyError
        ):

            normalize_action_proposal(

                "clear_cart",

                {"confirm": True}
            )


    def test_server_clear_arguments(self):

        operation = normalize_action_proposal(

            "clear_cart",

            {}
        )

        self.assertEqual(

            operation.arguments,

            {"confirm": True}
        )


    def test_replacement_preserves_quantity(self):

        operation = normalize_action_proposal(

            "replace_cart_item",

            {

                "old_dish_id": "D1",

                "new_dish_id": "D2"
            }
        )

        self.assertIsNone(

            operation.arguments["quantity"]
        )


    def test_same_dish_replacement_rejected(
        self
    ):

        with self.assertRaises(
            AgentActionPolicyError
        ):

            normalize_action_proposal(

                "replace_cart_item",

                {

                    "old_dish_id": "D1",

                    "new_dish_id": "D1"
                }
            )


    # ==========================================
    # SERVER ORDER CONFIRMATION
    # ==========================================

    def test_server_order_operation(self):

        operation = make_place_order_operation(

            "server-confirmation-123"
        )

        self.assertEqual(

            operation.tool_name,

            "place_order"
        )

        self.assertEqual(

            operation.arguments,

            {

                "confirmation_id": (

                    "server-confirmation-123"
                ),

                "confirm": True
            }
        )


    # ==========================================
    # EXACT OPERATION AUTHORIZATION
    # ==========================================

    def test_mismatched_operation_rejected(self):

        operation = normalize_action_proposal(

            "add_to_cart",

            {

                "dish_id": "D1",

                "quantity": 2
            }
        )

        policy = ExactActionAuthorization(
            operation
        )

        self.assertFalse(

            policy.try_authorize(

                "remove_from_cart",

                {"dish_id": "D1"}
            )
        )

        self.assertFalse(

            policy.try_authorize(

                "add_to_cart",

                {

                    "dish_id": "D2",

                    "quantity": 2
                }
            )
        )

        self.assertFalse(

            policy.try_authorize(

                "add_to_cart",

                {

                    "dish_id": "D1",

                    "quantity": 3
                }
            )
        )

        self.assertFalse(
            policy.consumed
        )

        self.assertTrue(

            policy.try_authorize(

                "add_to_cart",

                {

                    "dish_id": "D1",

                    "quantity": 2
                }
            )
        )


    def test_single_use_authorization(self):

        operation = normalize_action_proposal(

            "add_to_cart",

            {"dish_id": "D1"}
        )

        policy = ExactActionAuthorization(
            operation
        )

        self.assertTrue(

            policy.try_authorize(

                operation.tool_name,

                operation.arguments
            )
        )

        self.assertTrue(
            policy.consumed
        )

        self.assertFalse(

            policy.try_authorize(

                operation.tool_name,

                operation.arguments
            )
        )


    def test_read_only_operations_remain_available(
        self
    ):

        operation = normalize_action_proposal(

            "add_to_cart",

            {"dish_id": "D1"}
        )

        policy = ExactActionAuthorization(
            operation
        )

        self.assertTrue(

            policy.try_authorize(
                "view_cart",
                {}
            )
        )

        self.assertFalse(
            policy.consumed
        )

        self.assertTrue(

            policy.try_authorize(

                operation.tool_name,

                operation.arguments
            )
        )

        self.assertTrue(

            policy.try_authorize(
                "view_cart",
                {}
            )
        )


    def test_operation_arguments_are_immutable(
        self
    ):

        operation = normalize_action_proposal(

            "add_to_cart",

            {

                "dish_id": "D1",

                "quantity": 2
            }
        )

        arguments = operation.arguments

        arguments["quantity"] = 99

        self.assertEqual(

            operation.arguments["quantity"],

            2
        )


    def test_concurrent_authorization_single_use(
        self
    ):

        operation = normalize_action_proposal(

            "add_to_cart",

            {"dish_id": "D1"}
        )

        policy = ExactActionAuthorization(
            operation
        )

        def attempt(_):

            return policy.try_authorize(

                operation.tool_name,

                operation.arguments
            )

        with ThreadPoolExecutor(
            max_workers=8
        ) as executor:

            results = list(

                executor.map(
                    attempt,
                    range(20)
                )
            )

        self.assertEqual(

            results.count(True),

            1
        )

        self.assertEqual(

            results.count(False),

            19
        )


    def test_unknown_tool_rejected(self):

        with self.assertRaises(
            AgentActionPolicyError
        ):

            normalize_action_proposal(

                "delete_database",

                {}
            )


if __name__ == "__main__":

    unittest.main(verbosity=2)
