"""Authenticated HTTP interface to the persistent Twiggy Genie commerce agent."""
import logging
import sqlite3
import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from app.profile_api import get_authenticated_customer_id
from app.profile_service import (
    InvalidProfileCustomerError, ProfileCustomerNotFoundError,
    InactiveProfileCustomerError, ProfileDatabaseError, ProfileDataIntegrityError,
)
from app.conversation_service import (
    ConversationValidationError, ConversationNotFoundError, ConversationConflictError,
    create_conversation, list_conversations, get_conversation, get_conversation_history,
    rename_conversation, delete_conversation, require_turn, recover_expired_turn,
)
from app.agent_conversation_service import (
    submit_commerce_message, AgentConversationError, AgentTurnPersistenceError,
)
from app.agent_tool_activity import list_tool_events, serialize_public_result
from app.agent_guardrails import redact_user_credentials, sanitize_untrusted_text
from app.transaction_manager import database_transaction

logger = logging.getLogger(__name__)
PRIVATE_HEADERS = {"Cache-Control": "no-store", "Pragma": "no-cache",
                   "X-Content-Type-Options": "nosniff"}


def error_response(status, code, message, *, authentication=False):
    headers = dict(PRIVATE_HEADERS)
    if authentication:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse(status_code=status, content={"detail": {"code": code, "message": message}},
                        headers=headers)


class PrivateAgentRoute(APIRoute):
    """Apply identical private-response and error contracts to all agent endpoints."""

    def get_route_handler(self):
        original = super().get_route_handler()

        async def handle(request: Request):
            try:
                response = await original(request)
                response.headers.update(PRIVATE_HEADERS)
                return response
            except RequestValidationError:
                # The standard validation response may echo sensitive input.
                return error_response(422, "INVALID_REQUEST", "Invalid request body or parameters.")
            except HTTPException as error:
                if error.status_code in (401, 403):
                    return error_response(error.status_code, "AUTHENTICATION_REQUIRED",
                                          "Valid customer authentication is required.",
                                          authentication=error.status_code == 401)
                return error_response(error.status_code, "REQUEST_REJECTED", "Request rejected.")
            except (InvalidProfileCustomerError, ProfileCustomerNotFoundError, InactiveProfileCustomerError):
                return error_response(401, "AUTHENTICATION_REQUIRED", "Customer authentication is no longer valid.",
                                      authentication=True)
            except ConversationValidationError:
                return error_response(422, "INVALID_REQUEST", "Invalid conversation ID, message, title or parameters.")
            except ConversationNotFoundError:
                # Unknown and other-customer resources are deliberately identical.
                return error_response(404, "NOT_FOUND", "Conversation or turn not found.")
            except ConversationConflictError:
                return error_response(409, "CONVERSATION_CONFLICT",
                                      "Conversation operation conflicts with the current state. Check the existing turn.")
            except AgentTurnPersistenceError:
                return error_response(503, "TURN_OUTCOME_UNCERTAIN",
                                      "Outcome could not be verified. Reuse the same client request ID to inspect it; do not replay the operation.")
            except (AgentConversationError, ProfileDatabaseError, sqlite3.Error):
                return error_response(503, "AGENT_UNAVAILABLE", "Conversation service temporarily unavailable.")
            except ProfileDataIntegrityError:
                return error_response(500, "DATA_INTEGRITY_ERROR", "Customer data integrity verification failed.")
            except Exception as error:
                # No provider responses, bearer tokens, SQL or customer messages in logs.
                logger.error("Agent HTTP request failed: %s", type(error).__name__)
                return error_response(500, "INTERNAL_ERROR", "Unable to complete the conversation request.")

        return handle


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CreateConversationRequest(StrictRequest):
    title: str = Field(default="New conversation", min_length=1, max_length=120)


class RenameConversationRequest(StrictRequest):
    title: str = Field(min_length=1, max_length=120)


class SubmitMessageRequest(StrictRequest):
    user_text: str = Field(min_length=1, max_length=4000)
    client_request_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]{1,128}$")


class ConversationResponse(BaseModel):
    id: str
    title: str
    revision: int
    created_at: int
    updated_at: int


class ConversationListResponse(BaseModel):
    conversations: list[ConversationResponse]
    limit: int
    offset: int


class TurnResponse(BaseModel):
    id: str
    conversation_id: str
    client_request_id: str
    position: int
    status: Literal["RUNNING", "COMPLETED", "FAILED"]
    user_text: str
    assistant_text: str | None
    failure_code: str | None
    provider: str | None
    model: str | None
    input_tokens: int
    output_tokens: int
    latency_ms: int | None
    created_at: int
    finished_at: int | None
    lease_expires_at: int | None


class ToolEventResponse(BaseModel):
    id: int
    turn_id: str
    sequence: int
    tool_name: str
    event_type: Literal["STARTED", "SUCCEEDED", "FAILED", "BLOCKED"]
    public_summary: str
    result: dict[str, Any] | None
    duration_ms: int | None
    created_at: int


class ConversationHistoryResponse(BaseModel):
    conversation: ConversationResponse
    turns: list[TurnResponse]
    limit: int


class SubmitMessageResponse(BaseModel):
    created: bool
    turn: TurnResponse
    tool_events: list[ToolEventResponse]


class ToolEventsResponse(BaseModel):
    events: list[ToolEventResponse]
    next_after_sequence: int
    limit: int


def public_conversation(record):
    # The allowlist deliberately omits internal owner identifiers.
    return ConversationResponse.model_validate(record)


def public_turn(record):
    data = dict(record)
    # The stored message remains unchanged for idempotency and approvals.
    data["user_text"] = redact_user_credentials(data["user_text"])
    # Approval text must remain the exact server-authored persisted text.
    return TurnResponse.model_validate(data)


def public_event(record):
    data = dict(record)
    data["public_summary"] = sanitize_untrusted_text(data["public_summary"])
    result = data.get("result")
    if result is not None:
        # Reapply the existing public-field allowlist even for legacy events.
        # Preserve the special truncated marker from the stored audit.
        data["result"] = ({"truncated": True} if result == {"truncated": True}
                          else json.loads(serialize_public_result(result)))
    return ToolEventResponse.model_validate(data)


def read_turn(user_id, conversation_id, turn_id):
    # Use the existing transaction and ownership contract for any turn state.
    with database_transaction() as conn:
        return require_turn(conn, user_id, conversation_id, turn_id)


agent_router = APIRouter(prefix="/api/agent", tags=["AI Agent"], route_class=PrivateAgentRoute)
CustomerId = Annotated[str, Depends(get_authenticated_customer_id)]


@agent_router.post("/conversations", response_model=ConversationResponse, status_code=201)
def create_conversation_endpoint(request: CreateConversationRequest, user_id: CustomerId):
    return public_conversation(create_conversation(user_id, request.title))


@agent_router.get("/conversations", response_model=ConversationListResponse)
def list_conversations_endpoint(user_id: CustomerId, limit: int = Query(50, ge=1, le=100),
                                offset: int = Query(0, ge=0, le=1000000)):
    return ConversationListResponse(conversations=[public_conversation(r) for r in list_conversations(user_id, limit, offset)],
                                    limit=limit, offset=offset)


@agent_router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
def get_conversation_endpoint(conversation_id: str, user_id: CustomerId):
    return public_conversation(get_conversation(user_id, conversation_id))


@agent_router.patch("/conversations/{conversation_id}", response_model=ConversationResponse)
def rename_conversation_endpoint(conversation_id: str, request: RenameConversationRequest, user_id: CustomerId):
    return public_conversation(rename_conversation(user_id, conversation_id, request.title))


@agent_router.delete("/conversations/{conversation_id}")
def delete_conversation_endpoint(conversation_id: str, user_id: CustomerId):
    # Deletion is owner-scoped, transactional and cannot erase running
    # operations. Placed orders and the cart are separate resources.
    return delete_conversation(user_id, conversation_id)


@agent_router.get("/conversations/{conversation_id}/history", response_model=ConversationHistoryResponse)
def conversation_history_endpoint(conversation_id: str, user_id: CustomerId,
                                  limit: int = Query(50, ge=1, le=100)):
    data = get_conversation_history(user_id, conversation_id, limit)
    return ConversationHistoryResponse(conversation=public_conversation(data["conversation"]),
                                       turns=[public_turn(r) for r in data["turns"]], limit=limit)


@agent_router.post("/conversations/{conversation_id}/messages", response_model=SubmitMessageResponse,
                   responses={202: {"model": SubmitMessageResponse, "description": "Existing turn still running"}})
async def submit_message_endpoint(conversation_id: str, request: SubmitMessageRequest,
                                  response: Response, user_id: CustomerId):
    # Customer identity, commerce authorization and MCP endpoint are server-owned.
    # Only text and an idempotency key are accepted from the authenticated client.
    result = await submit_commerce_message(user_id, conversation_id, request.user_text, request.client_request_id)
    turn = public_turn(result["turn"])
    if turn.status == "RUNNING":
        response.status_code = 202
    return SubmitMessageResponse(created=result["created"], turn=turn,
                                 tool_events=[public_event(e) for e in result["tool_events"]])


@agent_router.get("/conversations/{conversation_id}/turns/{turn_id}", response_model=TurnResponse)
def get_turn_endpoint(conversation_id: str, turn_id: str, user_id: CustomerId):
    return public_turn(read_turn(user_id, conversation_id, turn_id))


@agent_router.get("/conversations/{conversation_id}/turns/{turn_id}/events", response_model=ToolEventsResponse)
def get_tool_events_endpoint(conversation_id: str, turn_id: str, user_id: CustomerId,
                             limit: int = Query(100, ge=1, le=200),
                             after_sequence: int = Query(0, ge=0, le=1000000000)):
    events = [public_event(e) for e in list_tool_events(user_id, conversation_id, turn_id, limit, after_sequence)]
    return ToolEventsResponse(events=events, next_after_sequence=events[-1].sequence if events else after_sequence,
                              limit=limit)


@agent_router.post("/conversations/{conversation_id}/turns/{turn_id}/recover", response_model=TurnResponse)
def recover_turn_endpoint(conversation_id: str, turn_id: str, user_id: CustomerId):
    # No arbitrary failure codes, leases, or user-provided authorization are accepted.
    # Existing service rejects active leases and uncertain external mutations.
    return public_turn(recover_expired_turn(user_id, conversation_id, turn_id))


# ==========================================
# AUTHENTICATED SERVER-SENT EVENTS
# ==========================================

from fastapi.responses import StreamingResponse
from app.agent_streaming import begin_stream_message, iter_turn_stream, read_stream_turn


@agent_router.post("/conversations/{conversation_id}/messages/stream",
                   response_class=StreamingResponse,
                   responses={200: {"content": {"text/event-stream": {}}}})
async def submit_stream_endpoint(conversation_id: str, request: SubmitMessageRequest,
                                 user_id: CustomerId):
    beginning, job = await begin_stream_message(
        user_id, conversation_id, request.user_text, request.client_request_id
    )
    turn = beginning["turn"]
    return StreamingResponse(
        iter_turn_stream(user_id, conversation_id, turn["id"], created=beginning["created"], job=job),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"}
    )


@agent_router.get("/conversations/{conversation_id}/turns/{turn_id}/stream",
                  response_class=StreamingResponse,
                  responses={200: {"content": {"text/event-stream": {}}}})
async def reconnect_stream_endpoint(conversation_id: str, turn_id: str, user_id: CustomerId,
                                    after_sequence: int = Query(0, ge=0, le=1000000000)):
    # Verify ownership before response headers are sent. Reconnect never
    # creates a turn, calls the provider, or dispatches an MCP operation.
    import asyncio
    await asyncio.to_thread(read_stream_turn, user_id, conversation_id, turn_id)
    return StreamingResponse(
        iter_turn_stream(user_id, conversation_id, turn_id, after_sequence=after_sequence),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"}
    )
