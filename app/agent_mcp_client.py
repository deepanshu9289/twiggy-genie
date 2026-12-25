
import asyncio
import json
import time

from contextlib import (
    asynccontextmanager
)

from dataclasses import dataclass

from urllib.parse import urlsplit

import httpx

from jsonschema import (
    Draft202012Validator,
    ValidationError,
    SchemaError
)

from mcp import ClientSession

from mcp.client.streamable_http import (
    streamable_http_client
)

from app.mcp_security import (
    create_mcp_access_token,
    MCP_RESOURCE_URL
)

from app.agent_tool_activity import (
    TOOL_LABELS,
    start_tool_event,
    finish_tool_event,
    block_tool_event
)


# ==========================================
# MCP CLIENT CONFIGURATION
# ==========================================


MCP_REQUEST_TIMEOUT = 30

MAX_TOOL_ARGUMENT_BYTES = 32768

APPROVED_TOOLS = frozenset(
    TOOL_LABELS
)


READ_ONLY_TOOLS = frozenset({

    "search_restaurants",

    "get_menu",

    "view_cart",

    "track_order",

    "get_order_history"
})


# ==========================================
# MCP CLIENT ERRORS
# ==========================================


class AgentMCPError(Exception):

    pass


class AgentMCPConnectionError(
    AgentMCPError
):

    pass


class AgentMCPValidationError(
    AgentMCPError
):

    pass


class AgentMCPAuthorizationError(
    AgentMCPError
):

    pass


class AgentMCPExecutionError(
    AgentMCPError
):

    def __init__(
        self,
        message,
        outcome_unknown=False
    ):

        super().__init__(message)

        self.outcome_unknown = outcome_unknown


# ==========================================
# MCP TOOL DEFINITION
# ==========================================


@dataclass(frozen=True)
class MCPToolDefinition:

    name: str

    description: str

    input_schema: dict

    output_schema: dict


# ==========================================
# TRUSTED MCP ENDPOINT VALIDATION
# ==========================================


def validate_mcp_endpoint(
    endpoint=None
):

    configured = str(
        MCP_RESOURCE_URL
    )

    endpoint = (
        configured
        if endpoint is None
        else endpoint
    )

    if not isinstance(endpoint, str):

        raise AgentMCPValidationError(
            "Invalid MCP endpoint."
        )

    try:

        target = urlsplit(endpoint)

        trusted = urlsplit(configured)

        target_port = target.port

        trusted_port = trusted.port

    except ValueError as error:

        raise AgentMCPValidationError(
            "Invalid MCP endpoint."
        ) from error

    if (

        target.username is not None

        or target.password is not None

        or target.query

        or target.fragment

        or target.path != "/mcp"

        or target.scheme not in (
            "http",
            "https"
        )
    ):

        raise AgentMCPValidationError(
            "Unapproved MCP endpoint."
        )

    loopback_hosts = {
        "localhost",
        "127.0.0.1",
        "::1"
    }

    if (

        target.hostname in loopback_hosts

        and trusted.hostname in loopback_hosts

        and target.scheme == trusted.scheme
    ):

        # Permit isolated local test servers
        # running on temporary loopback ports.

        return endpoint

    if (

        target.scheme != "https"

        or target.scheme != trusted.scheme

        or target.hostname != trusted.hostname

        or target_port != trusted_port
    ):

        raise AgentMCPValidationError(
            "MCP endpoint does not match "
            "the trusted resource configuration."
        )

    return endpoint


# ==========================================
# DEFAULT TOOL AUTHORIZATION POLICY
# ==========================================


def default_tool_authorization(
    tool_name,
    arguments
):

    if tool_name not in READ_ONLY_TOOLS:

        raise AgentMCPAuthorizationError(
            "This MCP tool requires explicit "
            "server-side authorization."
        )


# ==========================================
# AUTHENTICATED AGENT MCP CLIENT
# ==========================================


class AgentMCPClient:

    def __init__(
        self,
        session,
        user_id,
        authorization_policy=None
    ):

        self._session = session

        self.user_id = user_id

        self._authorization_policy = (
            authorization_policy
            if authorization_policy is not None
            else default_tool_authorization
        )

        self._tools = {}

    # ======================================
    # DISCOVER REGISTERED MCP TOOLS
    # ======================================

    async def discover_tools(self):

        try:

            result = await asyncio.wait_for(
                self._session.list_tools(),
                timeout=MCP_REQUEST_TIMEOUT
            )

        except Exception as error:

            raise AgentMCPConnectionError(
                "Unable to discover MCP tools."
            ) from error

        if getattr(
            result,
            "nextCursor",
            None
        ):

            raise AgentMCPValidationError(
                "Unexpected paginated MCP tool list."
            )

        definitions = {}

        names = [
            tool.name
            for tool in result.tools
        ]

        if (

            len(names) != len(set(names))

            or set(names) != APPROVED_TOOLS
        ):

            raise AgentMCPValidationError(
                "Unexpected MCP tool registration."
            )

        for tool in result.tools:

            input_schema = tool.inputSchema

            output_schema = tool.outputSchema

            if (

                not isinstance(input_schema, dict)

                or not isinstance(output_schema, dict)
            ):

                raise AgentMCPValidationError(
                    "MCP tool schema is unavailable."
                )

            try:

                Draft202012Validator.check_schema(
                    input_schema
                )

                Draft202012Validator.check_schema(
                    output_schema
                )

            except SchemaError as error:

                raise AgentMCPValidationError(
                    "Invalid MCP tool schema."
                ) from error

            definitions[tool.name] = (
                MCPToolDefinition(
                    name=tool.name,
                    description=(
                        tool.description or ""
                    ),
                    input_schema=input_schema,
                    output_schema=output_schema
                )
            )

        self._tools = definitions

        return list(
            definitions.values()
        )

    # ======================================
    # VALIDATE TOOL ARGUMENTS
    # ======================================

    def validate_tool_arguments(
        self,
        tool_name,
        arguments
    ):

        if (

            not isinstance(tool_name, str)

            or tool_name not in APPROVED_TOOLS

            or tool_name not in self._tools
        ):

            raise AgentMCPValidationError(
                "Unapproved or undiscovered MCP tool."
            )

        if not isinstance(arguments, dict):

            raise AgentMCPValidationError(
                "MCP arguments must be an object."
            )

        try:

            serialized = json.dumps(
                arguments,
                allow_nan=False
            ).encode("utf-8")

        except (
            TypeError,
            ValueError
        ) as error:

            raise AgentMCPValidationError(
                "Invalid MCP arguments."
            ) from error

        if len(serialized) > MAX_TOOL_ARGUMENT_BYTES:

            raise AgentMCPValidationError(
                "MCP arguments exceed the size limit."
            )

        schema = self._tools[
            tool_name
        ].input_schema

        properties = schema.get(
            "properties",
            {}
        )

        if set(arguments) - set(properties):

            raise AgentMCPValidationError(
                "Unexpected MCP tool arguments."
            )

        try:

            Draft202012Validator(
                schema
            ).validate(arguments)

        except ValidationError as error:

            raise AgentMCPValidationError(
                "MCP tool arguments failed validation."
            ) from error

        return arguments

    # ======================================
    # AUTHORIZED MCP TOOL EXECUTION
    # ======================================

    async def call_tool(
        self,
        tool_name,
        arguments=None,
        before_dispatch=None
    ):

        arguments = (
            {}
            if arguments is None
            else arguments
        )

        arguments = self.validate_tool_arguments(
            tool_name,
            arguments
        )

        # This authorization policy is supplied
        # by trusted server-side application code.
        # The LLM cannot supply or override it.

        self._authorization_policy(
            tool_name,
            arguments
        )

        # Verify that server-side authorization
        # did not introduce invalid arguments.

        arguments = self.validate_tool_arguments(
            tool_name,
            arguments
        )

        if before_dispatch is not None:

            await before_dispatch()

        mutation = (
            tool_name not in READ_ONLY_TOOLS
        )

        try:

            result = await asyncio.wait_for(

                self._session.call_tool(
                    tool_name,
                    arguments=arguments
                ),

                timeout=MCP_REQUEST_TIMEOUT
            )

        except Exception as error:

            raise AgentMCPExecutionError(

                "MCP tool execution failed.",

                outcome_unknown=mutation

            ) from error

        if result.isError:

            raise AgentMCPExecutionError(

                "MCP tool returned an error.",

                outcome_unknown=mutation
            )

        content = result.structuredContent

        if not isinstance(content, dict):

            raise AgentMCPExecutionError(

                "MCP tool returned invalid structured data.",

                outcome_unknown=mutation
            )

        try:

            Draft202012Validator(
                self._tools[tool_name].output_schema
            ).validate(content)

        except ValidationError as error:

            raise AgentMCPExecutionError(

                "MCP tool response failed validation.",

                outcome_unknown=mutation

            ) from error

        return content


# ==========================================
# PER-CUSTOMER MCP SESSION
# ==========================================


@asynccontextmanager
async def open_agent_mcp_session(
    user_id,
    authorization_policy=None,
    endpoint=None
):

    endpoint = validate_mcp_endpoint(
        endpoint
    )

    token = await asyncio.to_thread(
        create_mcp_access_token,
        user_id
    )

    headers = {
        "Authorization": f"Bearer {token}"
    }

    async with httpx.AsyncClient(

        headers=headers,

        timeout=httpx.Timeout(
            30,
            read=60
        ),

        follow_redirects=False,

        trust_env=False

    ) as http_client:

        async with streamable_http_client(

            url=endpoint,

            http_client=http_client

        ) as (
            read_stream,
            write_stream,
            _
        ):

            async with ClientSession(

                read_stream,

                write_stream

            ) as session:

                try:

                    await asyncio.wait_for(

                        session.initialize(),

                        timeout=MCP_REQUEST_TIMEOUT
                    )

                except Exception as error:

                    raise AgentMCPConnectionError(
                        "Unable to initialize the "
                        "authenticated MCP session."
                    ) from error

                agent_client = AgentMCPClient(
                    session=session,
                    user_id=user_id,
                    authorization_policy=(
                        authorization_policy
                    )
                )

                await agent_client.discover_tools()

                yield agent_client


# ==========================================
# AUDITED CONVERSATION TOOL EXECUTION
# ==========================================


async def execute_conversation_tool(
    client,
    user_id,
    conversation_id,
    turn_id,
    tool_name,
    arguments=None
):

    if client.user_id != user_id:

        raise AgentMCPAuthorizationError(
            "MCP session customer mismatch."
        )

    started_event = None

    started_at = time.perf_counter()

    async def before_dispatch():

        nonlocal started_event

        started_event = await asyncio.to_thread(

            start_tool_event,

            user_id,

            conversation_id,

            turn_id,

            tool_name
        )

    try:

        result = await client.call_tool(

            tool_name,

            arguments,

            before_dispatch=before_dispatch
        )

    except AgentMCPAuthorizationError:

        if tool_name in APPROVED_TOOLS:

            await asyncio.to_thread(

                block_tool_event,

                user_id,

                conversation_id,

                turn_id,

                tool_name
            )

        raise

    except AgentMCPExecutionError as error:

        if (

            started_event is not None

            and not error.outcome_unknown
        ):

            duration_ms = int(
                (
                    time.perf_counter()
                    - started_at
                ) * 1000
            )

            await asyncio.to_thread(

                finish_tool_event,

                user_id,

                conversation_id,

                turn_id,

                started_event["id"],

                False,

                None,

                duration_ms
            )

        # An uncertain mutating operation remains
        # unresolved and must not be automatically
        # replayed or assumed to have failed.

        raise

    duration_ms = int(
        (
            time.perf_counter()
            - started_at
        ) * 1000
    )

    await asyncio.to_thread(

        finish_tool_event,

        user_id,

        conversation_id,

        turn_id,

        started_event["id"],

        True,

        result,

        duration_ms
    )

    return result
