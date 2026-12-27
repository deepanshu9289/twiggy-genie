from app.agent_customer_context import (
    AgentCustomerContextError
)
import asyncio
from app.agent_guardrails import sanitize_assistant_history, redact_user_credentials

from app.ai_config import load_ai_config

from app.conversation_service import (
    begin_turn,
    get_conversation_history,
    get_running_turn,
    renew_turn_lease,
    complete_turn,
    fail_turn
)

from app.agent_tool_activity import (
    list_tool_events
)

from app.agent_reasoning import (
    run_read_only_agent,
    AgentReasoningError,
    AgentReasoningLimitError,
    AgentReasoningSecurityError
)

from app.gemini_provider import (
    GeminiProviderError
)

from app.agent_mcp_client import (
    AgentMCPError
)


MAX_HISTORY_TURNS = 12

MAX_HISTORY_CHARACTERS = 48000

TURN_LEASE_SECONDS = 300

LEASE_RENEWAL_INTERVAL = 45


# ==========================================
# SERVICE ERRORS
# ==========================================


class AgentConversationError(Exception):
    pass


class AgentTurnPersistenceError(
    AgentConversationError
):
    pass


class AgentConversationContextError(
    AgentConversationError
):
    pass


# ==========================================
# MODEL MESSAGE CREATION
# ==========================================


def make_message(role, text):

    if role not in ("user", "model"):

        raise AgentConversationContextError(
            "Invalid conversation message role."
        )

    if (

        not isinstance(text, str)

        or not text.strip()
    ):

        raise AgentConversationContextError(
            "Invalid conversation message text."
        )

    return {

        "role": role,

        "parts": [
            {
                "text": text
            }
        ]
    }


# ==========================================
# PERSISTENT CONTEXT CONSTRUCTION
# ==========================================


def redact_checkout_location_for_model(text):
    # Keep the exact approved text in SQLite and the customer response.
    # Only the provider-facing conversation history is privacy-filtered.
    if isinstance(text, str) and text.startswith((
        "Your Twiggy Genie order preview:",
        "Second confirmation required for a high-value order."
    )):
        return "\n".join(
            "Delivery: saved default address on file."
            if line.startswith("Delivery: saved default address ") else line
            for line in text.splitlines()
        )
    return text


def build_model_contents(
    history,
    current_turn
):

    if (

        not isinstance(history, dict)

        or not isinstance(
            history.get("turns"),
            list
        )
    ):

        raise AgentConversationContextError(
            "Invalid conversation history."
        )

    if current_turn["status"] != "RUNNING":

        raise AgentConversationContextError(
            "Current conversation turn is not running."
        )

    current_id = current_turn["id"]

    current_text = current_turn["user_text"]

    current_message = make_message(
        "user",
        redact_user_credentials(current_text)
    )

    previous_turns = []

    current_found = False

    for turn in history["turns"]:

        if (

            turn["user_id"] != current_turn["user_id"]

            or turn["conversation_id"]
            != current_turn["conversation_id"]
        ):

            raise AgentConversationContextError(
                "Conversation ownership mismatch."
            )

        if turn["id"] == current_id:

            if (

                turn["status"] != "RUNNING"

                or turn["user_text"] != current_text
            ):

                raise AgentConversationContextError(
                    "Current conversation turn changed."
                )

            current_found = True

            break

        if turn["status"] == "COMPLETED":

            previous_turns.append(turn)

    if not current_found:

        raise AgentConversationContextError(
            "Current turn missing from history."
        )

    selected_pairs = []

    character_count = len(current_text)

    # Select recent complete message pairs.
    # Failed or interrupted turns are omitted.
    for turn in reversed(
        previous_turns[-MAX_HISTORY_TURNS:]
    ):

        user_text = turn["user_text"]

        assistant_text = sanitize_assistant_history(redact_checkout_location_for_model(turn["assistant_text"]))

        user_message = make_message(
            "user",
            redact_user_credentials(user_text)
        )

        assistant_message = make_message(
            "model",
            assistant_text
        )

        pair_characters = (

            len(user_text)

            + len(assistant_text)
        )

        if (

            character_count + pair_characters

            > MAX_HISTORY_CHARACTERS
        ):

            break

        selected_pairs.append((
            user_message,
            assistant_message
        ))

        character_count += pair_characters

    contents = []

    # Restore chronological order.
    for user_message, assistant_message in reversed(
        selected_pairs
    ):

        contents.append(
            user_message
        )

        contents.append(
            assistant_message
        )

    contents.append(
        current_message
    )

    return contents


# ==========================================
# ACTIVE TURN LEASE RENEWAL
# ==========================================


async def maintain_turn_lease(

    user_id,

    conversation_id,

    turn_id,

    stop_event
):

    while not stop_event.is_set():

        try:

            await asyncio.wait_for(

                stop_event.wait(),

                timeout=LEASE_RENEWAL_INTERVAL
            )

            return

        except asyncio.TimeoutError:

            if stop_event.is_set():

                return

            await asyncio.to_thread(

                renew_turn_lease,

                user_id,

                conversation_id,

                turn_id,

                TURN_LEASE_SECONDS
            )


# ==========================================
# SAFE FAILURE CLASSIFICATION
# ==========================================


def classify_failure(error):
    # AnyIO may wrap a provider/MCP failure in a nested exception group.
    # Classify a single consistent cause without exposing the exception text
    # or treating an ambiguous multi-error group as an identifiable failure.
    try:
        from builtins import BaseExceptionGroup
    except ImportError:
        from exceptiongroup import BaseExceptionGroup
    group_type = (BaseExceptionGroup,)
    if isinstance(error, group_type):
        leaves = []
        pending = list(error.exceptions)
        while pending and len(leaves) < 32 and len(pending) < 64:
            item = pending.pop()
            if isinstance(item, group_type):
                pending.extend(item.exceptions)
            else:
                leaves.append(item)
        if not pending and leaves:
            codes = {classify_failure(item) for item in leaves}
            if len(codes) == 1:
                return codes.pop()
        return "INTERNAL_ERROR"

    if isinstance(
        error,
        AgentReasoningSecurityError
    ):

        return "AGENT_SECURITY_ERROR"

    if isinstance(
        error,
        AgentReasoningLimitError
    ):

        return "AGENT_LIMIT_REACHED"

    if isinstance(
        error,
        GeminiProviderError
    ):

        return "AI_PROVIDER_ERROR"

    if isinstance(
        error,
        AgentMCPError
    ):

        return "MCP_EXECUTION_ERROR"

    if isinstance(
        error,
        AgentReasoningError
    ):

        return "AGENT_REASONING_ERROR"

    if isinstance(
        error,
        (
            AgentConversationContextError,
            AgentCustomerContextError
        )
    ):

        return "CONVERSATION_CONTEXT_ERROR"
    return "INTERNAL_ERROR"


# ==========================================
# PERSISTED TURN RESPONSE
# ==========================================


async def build_turn_response(
    turn,
    created
):

    events = await asyncio.to_thread(

        list_tool_events,

        turn["user_id"],

        turn["conversation_id"],

        turn["id"]
    )

    return {

        "created": created,

        "turn": turn,

        "tool_events": events
    }


# ==========================================
# RUN AGENT WITH LEASE MAINTENANCE
# ==========================================


async def execute_active_turn(

    user_id,

    conversation_id,

    turn_id,

    contents,

    endpoint=None,
    commerce_enabled=False
):

    await asyncio.to_thread(

        renew_turn_lease,

        user_id,

        conversation_id,

        turn_id,

        TURN_LEASE_SECONDS
    )

    stop_event = asyncio.Event()

    lease_task = asyncio.create_task(

        maintain_turn_lease(

            user_id,

            conversation_id,

            turn_id,

            stop_event
        )
    )

    try:

        if commerce_enabled:
            from app.agent_cart_planning import run_commerce_agent
            return await run_commerce_agent(
                user_id, conversation_id, turn_id, contents, endpoint=endpoint
            )
        return await run_read_only_agent(

            user_id=user_id,

            conversation_id=conversation_id,

            turn_id=turn_id,

            contents=contents,

            endpoint=endpoint
        )

    finally:

        stop_event.set()

        # Wait for any active lease renewal.
        # A renewal failure must not be ignored.
        await lease_task


# ==========================================
# MAIN PERSISTENT AGENT CONVERSATION
# ==========================================


async def submit_agent_message(

    user_id,

    conversation_id,

    user_text,

    client_request_id,

    endpoint=None,
    *,
    commerce_enabled=False
):

    # The existing service atomically checks:
    #
    # - Customer and conversation ownership.
    # - Request identity.
    # - Duplicate request consistency.
    # - Existing active conversation turns.

    beginning = await asyncio.to_thread(

        begin_turn,

        user_id,

        conversation_id,

        user_text,

        client_request_id,

        TURN_LEASE_SECONDS
    )

    return await execute_begun_agent_message(
        beginning, endpoint=endpoint, commerce_enabled=commerce_enabled
    )


async def execute_begun_agent_message(beginning, endpoint=None, *, commerce_enabled=False):
    """Execute only the already-reserved turn supplied by trusted server code."""
    turn = beginning["turn"]

    # Duplicate requests return persisted state.
    # They never execute the AI agent again.

    if not beginning["created"]:

        return await build_turn_response(

            turn,

            created=False
        )

    # Use canonical database identities.
    user_id = turn["user_id"]

    conversation_id = turn["conversation_id"]

    turn_id = turn["id"]

    try:

        config = load_ai_config(
            require_api_key=True
        )

        current_turn = await asyncio.to_thread(

            get_running_turn,

            user_id,

            conversation_id,

            turn_id
        )

        history = await asyncio.to_thread(

            get_conversation_history,

            user_id,

            conversation_id,

            100
        )

        contents = build_model_contents(

            history,

            current_turn
        )

        reasoning_result = await execute_active_turn(

            user_id,

            conversation_id,

            turn_id,

            contents,

            endpoint=endpoint,
            **({"commerce_enabled": True} if commerce_enabled else {})
        )

        # The existing complete_turn operation
        # verifies the active turn and prevents
        # unresolved tool operations from closing.

        finished_turn = await asyncio.to_thread(

            complete_turn,

            user_id,

            conversation_id,

            turn_id,

            reasoning_result.assistant_text,

            config.provider,

            (
                reasoning_result.model_version

                or config.model
            ),

            reasoning_result.input_tokens,

            reasoning_result.output_tokens,

            reasoning_result.latency_ms
        )

    except asyncio.CancelledError:

        # A disconnected client must not cause
        # automatic replay of an existing request.

        try:

            await asyncio.shield(

                asyncio.to_thread(

                    fail_turn,

                    user_id,

                    conversation_id,

                    turn_id,

                    "REQUEST_CANCELLED"
                )
            )

        except Exception:

            # An unresolved operation or failed
            # persistence must remain recoverable.
            # Never force the database state.
            pass

        raise

    except Exception as error:

        failure_code = classify_failure(
            error
        )

        try:

            finished_turn = await asyncio.to_thread(

                fail_turn,

                user_id,

                conversation_id,

                turn_id,

                failure_code
            )

        except Exception:

            # Do not claim completion or failure
            # when the stored outcome is uncertain.
            # Recovery must verify actual state.

            raise AgentTurnPersistenceError(

                "Conversation outcome could not "
                "be safely finalized. Retry using "
                "the same request ID to inspect "
                "its persisted state."

            ) from None

    return await build_turn_response(

        finished_turn,

        created=True
    )


async def submit_commerce_message(user_id, conversation_id, user_text,
                                  client_request_id, endpoint=None):
    # Production conversational cart entry point. No LLM-supplied authorization flag.
    return await submit_agent_message(
        user_id, conversation_id, user_text, client_request_id,
        endpoint=endpoint, commerce_enabled=True
    )
