from app.agent_mcp_client import (
    AgentMCPAuthorizationError
)
import json
import unicodedata

from dataclasses import dataclass
from threading import Lock

from app.agent_mcp_client import (
    READ_ONLY_TOOLS
)


CART_ACTIONS = frozenset({

    "add_to_cart",

    "update_cart_quantity",

    "remove_from_cart",

    "clear_cart",

    "replace_cart_item"
})


MODEL_PROPOSABLE_ACTIONS = (

    CART_ACTIONS

    | {

        "preview_order",

        "cancel_order"
    }
)


WRITE_ACTIONS = (

    MODEL_PROPOSABLE_ACTIONS

    | {"place_order"}
)


APPROVAL_WORDS = frozenset({

    "yes",

    "confirm",

    "approve",

    "yes confirm",

    "i confirm",

    "haan",

    "han",

    "ha",

    "हाँ",

    "हां",

    "जी हाँ"
})


REJECTION_WORDS = frozenset({

    "no",

    "reject",

    "do not proceed",

    "don't proceed",

    "nahi",

    "nahin",

    "ना",

    "नहीं"
})


# ==========================================
# ACTION POLICY ERRORS
# ==========================================


class AgentActionPolicyError(Exception):
    pass


# ==========================================
# EXACT CUSTOMER APPROVAL RECOGNITION
# ==========================================


def classify_customer_approval(user_text):

    if not isinstance(user_text, str):

        return "AMBIGUOUS"

    normalized = unicodedata.normalize(

        "NFKC",

        user_text
    )

    normalized = " ".join(

        normalized.casefold().split()
    )

    normalized = normalized.rstrip(".!").strip()

    if normalized in APPROVAL_WORDS:

        return "APPROVE"

    if normalized in REJECTION_WORDS:

        return "REJECT"

    # Mixed instructions, conditional approvals
    # and quoted statements must not be treated
    # as unconditional customer authorization.

    return "AMBIGUOUS"


# ==========================================
# ACTION ARGUMENT VALIDATION
# ==========================================


def validate_identifier(value):

    if (

        not isinstance(value, str)

        or not 1 <= len(value) <= 128

        or value != value.strip()

        or not value

        or any(
            ord(character) < 32
            for character in value
        )
    ):

        raise AgentActionPolicyError(
            "Invalid commerce identifier."
        )

    return value


def validate_quantity(value):

    if (

        isinstance(value, bool)

        or not isinstance(value, int)

        or not 1 <= value <= 99
    ):

        raise AgentActionPolicyError(
            "Quantity must be an integer "
            "between 1 and 99."
        )

    return value


def validate_argument_fields(

    arguments,

    required_fields,

    optional_fields=()
):

    if not isinstance(arguments, dict):

        raise AgentActionPolicyError(
            "Action arguments must be an object."
        )

    actual = set(arguments)

    required = set(required_fields)

    permitted = required | set(optional_fields)

    if (

        not required.issubset(actual)

        or not actual.issubset(permitted)
    ):

        raise AgentActionPolicyError(
            "Unexpected commerce action arguments."
        )


def canonical_arguments(arguments):

    if not isinstance(arguments, dict):

        raise AgentActionPolicyError(
            "Action arguments must be an object."
        )

    try:

        return json.dumps(

            arguments,

            sort_keys=True,

            ensure_ascii=False,

            allow_nan=False,

            separators=(",", ":")
        )

    except (TypeError, ValueError) as error:

        raise AgentActionPolicyError(
            "Invalid commerce action arguments."
        ) from error


# ==========================================
# IMMUTABLE EXACT OPERATION
# ==========================================


@dataclass(frozen=True)
class OperationSpec:

    tool_name: str

    arguments_json: str

    @property
    def arguments(self):

        # Return a fresh object so that callers
        # cannot modify the stored operation.

        return json.loads(
            self.arguments_json
        )


def make_operation(
    tool_name,
    arguments
):

    if tool_name not in WRITE_ACTIONS:

        raise AgentActionPolicyError(
            "Unsupported commerce operation."
        )

    return OperationSpec(

        tool_name=tool_name,

        arguments_json=canonical_arguments(
            arguments
        )
    )


# ==========================================
# AI ACTION PROPOSAL NORMALIZATION
# ==========================================


def normalize_action_proposal(

    tool_name,

    arguments
):

    # The AI may propose commerce operations.
    # A proposal is NOT customer authorization.

    if tool_name not in MODEL_PROPOSABLE_ACTIONS:

        raise AgentActionPolicyError(
            "The AI cannot propose this operation."
        )

    if tool_name == "add_to_cart":

        validate_argument_fields(

            arguments,

            required_fields=("dish_id",),

            optional_fields=("quantity",)
        )

        normalized = {

            "dish_id": validate_identifier(

                arguments["dish_id"]
            ),

            "quantity": validate_quantity(

                arguments.get("quantity", 1)
            )
        }

    elif tool_name == "update_cart_quantity":

        validate_argument_fields(

            arguments,

            required_fields=(
                "dish_id",
                "quantity"
            )
        )

        normalized = {

            "dish_id": validate_identifier(

                arguments["dish_id"]
            ),

            "quantity": validate_quantity(

                arguments["quantity"]
            )
        }

    elif tool_name == "remove_from_cart":

        validate_argument_fields(

            arguments,

            required_fields=("dish_id",)
        )

        normalized = {

            "dish_id": validate_identifier(

                arguments["dish_id"]
            )
        }

    elif tool_name == "replace_cart_item":

        validate_argument_fields(

            arguments,

            required_fields=(

                "old_dish_id",

                "new_dish_id"
            ),

            optional_fields=("quantity",)
        )

        old_dish_id = validate_identifier(

            arguments["old_dish_id"]
        )

        new_dish_id = validate_identifier(

            arguments["new_dish_id"]
        )

        if old_dish_id == new_dish_id:

            raise AgentActionPolicyError(
                "Replacement dishes must differ."
            )

        quantity = arguments.get("quantity")

        if quantity is not None:

            quantity = validate_quantity(
                quantity
            )

        normalized = {

            "old_dish_id": old_dish_id,

            "new_dish_id": new_dish_id,

            "quantity": quantity
        }

    elif tool_name == "clear_cart":

        # The model cannot supply a confirmation
        # flag. The server prepares the arguments.
        # Execution still requires authorization.

        validate_argument_fields(

            arguments,

            required_fields=()
        )

        normalized = {

            "confirm": True
        }

    elif tool_name == "preview_order":

        validate_argument_fields(

            arguments,

            required_fields=()
        )

        normalized = {}

    elif tool_name == "cancel_order":

        validate_argument_fields(

            arguments,

            required_fields=("order_id",)
        )

        normalized = {

            "order_id": validate_identifier(

                arguments["order_id"]
            )
        }

    else:

        raise AgentActionPolicyError(
            "Unsupported action proposal."
        )

    return make_operation(

        tool_name,

        normalized
    )


# ==========================================
# SERVER-OWNED ORDER PLACEMENT OPERATION
# ==========================================


def make_place_order_operation(
    confirmation_id
):

    # INTERNAL SERVER USE ONLY.
    #
    # The caller must obtain the confirmation ID
    # from a verified order preview or high-value
    # approval response.
    #
    # This operation is only executable after
    # the persistent customer approval workflow
    # has authorized it.
    #
    # Never populate this value from model text.

    return make_operation(

        "place_order",

        {

            "confirmation_id": (

                validate_identifier(
                    confirmation_id
                )
            ),

            "confirm": True
        }
    )


# ==========================================
# EXACT SINGLE-USE AUTHORIZATION
# ==========================================


class ExactActionAuthorization:

    """
    Authorizes one exact server-approved operation.

    This is an execution boundary, not an approval
    database. Only the trusted approval service
    may create it in the production workflow.
    """

    def __init__(self, operation):

        if not isinstance(
            operation,
            OperationSpec
        ):

            raise AgentActionPolicyError(
                "Invalid authorized operation."
            )

        if operation.tool_name not in WRITE_ACTIONS:

            raise AgentActionPolicyError(
                "Invalid authorized tool."
            )

        self._operation = operation

        self._consumed = False

        self._lock = Lock()


    @property
    def consumed(self):

        with self._lock:

            return self._consumed


    def __call__(self, tool_name, arguments):
        from app.agent_mcp_client import AgentMCPAuthorizationError
        if not self.try_authorize(tool_name, arguments):
            raise AgentMCPAuthorizationError("The operation does not match the unused server authorization.")

    def try_authorize(
        self,
        tool_name,
        arguments
    ):

        # Backend authentication and schema
        # validation still apply to read tools.

        if tool_name in READ_ONLY_TOOLS:

            return True

        if tool_name != self._operation.tool_name:

            return False

        try:

            supplied = canonical_arguments(
                arguments
            )

        except AgentActionPolicyError:

            return False

        with self._lock:

            if self._consumed:

                return False

            if supplied != self._operation.arguments_json:

                return False

            # Consume BEFORE actual dispatch.
            # An uncertain result must never
            # automatically reuse this grant.

            self._consumed = True

            return True

        def __call__(
            self,
            tool_name,
            arguments
        ):

            if not self.try_authorize(
                tool_name,
                arguments
            ):

                raise AgentMCPAuthorizationError(

                    "The operation does not match "
                    "the unused server authorization."
                )
