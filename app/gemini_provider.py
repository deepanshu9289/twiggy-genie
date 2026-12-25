import asyncio
import time
import json

from copy import deepcopy

from dataclasses import (
    dataclass,
    field
)

import httpx

from app.ai_config import (
    load_ai_config
)

from app.agent_mcp_client import (
    APPROVED_TOOLS
)


# ==========================================
# GEMINI API CONFIGURATION
# ==========================================


GEMINI_API_BASE = (
    "https://generativelanguage.googleapis.com"
    "/v1beta/models/"
)


MAX_REQUEST_BYTES = 1048576

MAX_RESPONSE_BYTES = 2097152

MAX_FUNCTION_CALLS_PER_RESPONSE = 13


# ==========================================
# GEMINI PROVIDER ERRORS
# ==========================================


class GeminiProviderError(Exception):

    pass


class GeminiProtocolError(
    GeminiProviderError
):

    pass


class GeminiRequestError(
    GeminiProviderError
):

    def __init__(
        self,
        message,
        status_code=None
    ):

        super().__init__(message)

        self.status_code = status_code


# ==========================================
# FUNCTION CALL REPRESENTATION
# ==========================================


@dataclass(frozen=True)
class GeminiFunctionCall:

    name: str

    arguments: dict = field(
        repr=False
    )

    call_id: str | None = None


# ==========================================
# TOKEN USAGE REPRESENTATION
# ==========================================


@dataclass(frozen=True)
class GeminiUsage:

    input_tokens: int = 0

    output_tokens: int = 0

    thinking_tokens: int = 0

    tool_prompt_tokens: int = 0

    total_tokens: int = 0

    reported: bool = False


# ==========================================
# MODEL RESPONSE REPRESENTATION
# ==========================================


@dataclass(frozen=True)
class GeminiResponse:

    text: str

    function_calls: tuple

    usage: GeminiUsage

    finish_reason: str

    model_version: str | None

    # Original provider message is retained
    # only for the current in-memory request.
    #
    # It must not be logged or persisted as
    # a public conversation response.

    model_content: dict = field(
        repr=False
    )


# ==========================================
# JSON VALIDATION AND SIZE LIMIT
# ==========================================


def encode_json(
    value,
    maximum_bytes=MAX_REQUEST_BYTES
):

    try:

        encoded = json.dumps(

            value,

            ensure_ascii=False,

            allow_nan=False,

            separators=(",", ":")

        ).encode("utf-8")

    except (
        TypeError,
        ValueError
    ) as error:

        raise GeminiProtocolError(
            "Invalid Gemini JSON payload."
        ) from error

    if len(encoded) > maximum_bytes:

        raise GeminiProtocolError(
            "Gemini payload exceeds its size limit."
        )

    return encoded


# ==========================================
# BUILD USER MESSAGE
# ==========================================


def make_user_content(text):

    if (
        not isinstance(text, str)
        or not text.strip()
    ):

        raise GeminiProtocolError(
            "Invalid user message."
        )

    return {
        "role": "user",
        "parts": [
            {
                "text": text
            }
        ]
    }


# ==========================================
# BUILD ASSISTANT HISTORY MESSAGE
# ==========================================


def make_model_content(text):

    if (
        not isinstance(text, str)
        or not text.strip()
    ):

        raise GeminiProtocolError(
            "Invalid assistant message."
        )

    return {

        "role": "model",

        "parts": [
            {
                "text": text
            }
        ]
    }


# ==========================================
# CONVERT MCP SCHEMAS TO GEMINI FUNCTIONS
# ==========================================


def build_function_declarations(
    tool_definitions
):

    declarations = []

    seen = set()

    for definition in tool_definitions:

        name = definition.name

        if (

            name not in APPROVED_TOOLS

            or name in seen
        ):

            raise GeminiProtocolError(
                "Invalid or duplicate tool declaration."
            )

        schema = deepcopy(
            definition.input_schema
        )

        if (

            not isinstance(schema, dict)

            or schema.get("type") != "object"
        ):

            raise GeminiProtocolError(
                "Invalid MCP input schema."
            )

        schema["additionalProperties"] = False

        description = (
            definition.description.strip()
            if definition.description
            else ""
        )

        if not description:

            description = (
                f"Execute the {name} MCP operation."
            )

        declarations.append({

            "name": name,

            "description": description,

            "parametersJsonSchema": schema
        })

        seen.add(name)

    return declarations


# ==========================================
# VALIDATE CONVERSATION CONTENT
# ==========================================


def validate_contents(contents):

    if (
        not isinstance(contents, list)
        or not contents
    ):

        raise GeminiProtocolError(
            "Gemini conversation is empty."
        )

    for content in contents:

        if not isinstance(content, dict):

            raise GeminiProtocolError(
                "Invalid conversation content."
            )

        if content.get("role") not in (
            "user",
            "model"
        ):

            raise GeminiProtocolError(
                "Invalid conversation role."
            )

        parts = content.get("parts")

        if (

            not isinstance(parts, list)

            or not parts

            or not all(
                isinstance(part, dict)
                for part in parts
            )
        ):

            raise GeminiProtocolError(
                "Invalid conversation message parts."
            )


# ==========================================
# TOKEN USAGE PARSING
# ==========================================


def read_token_count(
    metadata,
    name
):

    value = metadata.get(
        name,
        0
    )

    if (
        type(value) is not int
        or value < 0
    ):

        raise GeminiProtocolError(
            "Invalid model token usage."
        )

    return value


def parse_usage(payload):

    metadata = payload.get(
        "usageMetadata"
    )

    if metadata is None:

        return GeminiUsage()

    if not isinstance(metadata, dict):

        raise GeminiProtocolError(
            "Invalid Gemini usage metadata."
        )

    return GeminiUsage(

        input_tokens=read_token_count(
            metadata,
            "promptTokenCount"
        ),

        output_tokens=read_token_count(
            metadata,
            "candidatesTokenCount"
        ),

        thinking_tokens=read_token_count(
            metadata,
            "thoughtsTokenCount"
        ),

        tool_prompt_tokens=read_token_count(
            metadata,
            "toolUsePromptTokenCount"
        ),

        total_tokens=read_token_count(
            metadata,
            "totalTokenCount"
        ),

        reported=True
    )


# ==========================================
# PARSE STRUCTURED GEMINI RESPONSE
# ==========================================


def parse_gemini_response(
    payload,
    allowed_tool_names
):

    if not isinstance(payload, dict):

        raise GeminiProtocolError(
            "Invalid Gemini response."
        )

    candidates = payload.get(
        "candidates"
    )

    if (

        not isinstance(candidates, list)

        or len(candidates) != 1
    ):

        raise GeminiProtocolError(
            "Gemini returned no complete candidate."
        )

    candidate = candidates[0]

    if not isinstance(candidate, dict):

        raise GeminiProtocolError(
            "Invalid Gemini candidate."
        )

    finish_reason = candidate.get(
        "finishReason"
    )

    # Never execute tools from truncated,
    # blocked or incomplete model responses.

    if finish_reason != "STOP":

        raise GeminiProtocolError(
            "Gemini generation did not "
            "finish successfully."
        )

    model_content = candidate.get(
        "content"
    )

    if not isinstance(model_content, dict):

        raise GeminiProtocolError(
            "Gemini returned invalid model content."
        )

    if model_content.get(
        "role"
    ) != "model":

        raise GeminiProtocolError(
            "Invalid model response role."
        )

    parts = model_content.get(
        "parts"
    )

    if (

        not isinstance(parts, list)

        or not parts
    ):

        raise GeminiProtocolError(
            "Gemini returned empty model content."
        )

    text_parts = []

    function_calls = []

    seen_call_ids = set()

    allowed_tool_names = set(
        allowed_tool_names
    )

    for part in parts:

        if not isinstance(part, dict):

            raise GeminiProtocolError(
                "Invalid Gemini response part."
            )

        # Model thoughts are never included
        # in customer-visible output.

        if part.get("thought") is True:

            if "functionCall" in part:

                raise GeminiProtocolError(
                    "Invalid function call in thought part."
                )

            continue

        text = part.get("text")

        if isinstance(text, str):

            text_parts.append(text)

        if "functionCall" not in part:

            continue

        call = part["functionCall"]

        if not isinstance(call, dict):

            raise GeminiProtocolError(
                "Invalid Gemini function call."
            )

        name = call.get("name")

        arguments = call.get(
            "args",
            {}
        )

        call_id = call.get("id")

        if (

            not isinstance(name, str)

            or name not in allowed_tool_names

            or name not in APPROVED_TOOLS
        ):

            raise GeminiProtocolError(
                "Gemini proposed an unapproved tool."
            )

        if not isinstance(arguments, dict):

            raise GeminiProtocolError(
                "Invalid function call arguments."
            )

        if call_id is not None:

            if (

                not isinstance(call_id, str)

                or not call_id

                or len(call_id) > 512

                or call_id in seen_call_ids
            ):

                raise GeminiProtocolError(
                    "Invalid or duplicate function call ID."
                )

            seen_call_ids.add(call_id)

        function_calls.append(
            GeminiFunctionCall(

                name=name,

                arguments=deepcopy(arguments),

                call_id=call_id
            )
        )

    if len(function_calls) > (
        MAX_FUNCTION_CALLS_PER_RESPONSE
    ):

        raise GeminiProtocolError(
            "Too many proposed MCP tool calls."
        )

    text = "\n".join(
        text_parts
    ).strip()

    if not text and not function_calls:

        raise GeminiProtocolError(
            "Gemini returned no usable response."
        )

    model_version = payload.get(
        "modelVersion"
    )

    if not isinstance(model_version, str):

        model_version = None

    return GeminiResponse(

        text=text,

        function_calls=tuple(
            function_calls
        ),

        usage=parse_usage(payload),

        finish_reason=finish_reason,

        model_version=model_version,

        model_content=deepcopy(
            model_content
        )
    )


# ==========================================
# BUILD FUNCTION RESULT MESSAGE
# ==========================================


def make_function_results_content(
    response,
    results
):

    if (

        not isinstance(results, list)

        or len(results) != len(
            response.function_calls
        )

        or not results
    ):

        raise GeminiProtocolError(
            "Function results do not match "
            "the proposed tool calls."
        )

    parts = []

    for call, result in zip(

        response.function_calls,

        results
    ):

        if not isinstance(result, dict):

            raise GeminiProtocolError(
                "Function result must be an object."
            )

        function_response = {

            "name": call.name,

            "response": deepcopy(result)
        }

        if call.call_id is not None:

            function_response["id"] = (
                call.call_id
            )

        parts.append({

            "functionResponse": (
                function_response
            )
        })

    content = {

        "role": "user",

        "parts": parts
    }

    encode_json(content)

    return content


# ==========================================
# REAL GEMINI REST PROVIDER
# ==========================================


class GeminiProvider:

    def __init__(
        self,
        config=None,
        transport=None
    ):

        self.config = (

            config

            if config is not None

            else load_ai_config(
                require_api_key=True
            )
        )

        if (

            self.config.provider != "gemini"

            or not self.config.api_key
        ):

            raise GeminiProviderError(
                "Gemini provider is not configured."
            )

        # Custom transport is reserved for
        # isolated automated testing.

        self._transport = transport

    # ======================================
    # BUILD MODEL REQUEST
    # ======================================

    def build_request(

        self,

        contents,

        system_instruction,

        tool_definitions,

        force_tool_name=None
    ):

        validate_contents(contents)

        if (

            not isinstance(
                system_instruction,
                str
            )

            or not system_instruction.strip()
        ):

            raise GeminiProtocolError(
                "AI system instructions are required."
            )

        declarations = (
            build_function_declarations(
                tool_definitions
            )
        )

        payload = {

            "systemInstruction": {

                "parts": [
                    {
                        "text": system_instruction
                    }
                ]
            },

            "contents": deepcopy(contents),

            "generationConfig": {

                "candidateCount": 1,

                "maxOutputTokens": (
                    self.config.max_output_tokens
                )
            }
        }

        if declarations:

            payload["tools"] = [

                {
                    "functionDeclarations": (
                        declarations
                    )
                }
            ]

            function_config = {
                "mode": "AUTO"
            }

            if force_tool_name is not None:

                names = {
                    definition["name"]
                    for definition in declarations
                }

                if force_tool_name not in names:

                    raise GeminiProtocolError(
                        "Invalid forced tool name."
                    )

                function_config = {

                    "mode": "ANY",

                    "allowedFunctionNames": [
                        force_tool_name
                    ]
                }

            payload["toolConfig"] = {

                "functionCallingConfig": (
                    function_config
                )
            }

        elif force_tool_name is not None:

            raise GeminiProtocolError(
                "No tools available for forced calling."
            )

        return payload

    # ======================================
    # SEND ACTUAL GEMINI API REQUEST
    # ======================================


    async def generate(

        self,

        contents,

        system_instruction,

        tool_definitions,

        force_tool_name=None
    ):

        tool_definitions = list(
            tool_definitions
        )

        payload = self.build_request(

            contents,

            system_instruction,

            tool_definitions,

            force_tool_name
        )

        encoded = encode_json(
            payload
        )

        url = (

            GEMINI_API_BASE

            + self.config.model

            + ":generateContent"
        )

        headers = {

            "x-goog-api-key": (
                self.config.api_key
            ),

            "Content-Type": "application/json",

            "Accept": "application/json"
        }

        max_attempts = 3

        deadline = time.monotonic() + min(
            90,
            self.config.timeout_seconds * 2
        )

        async def request_once(client):

            async with client.stream(

                "POST",

                url,

                headers=headers,

                content=encoded

            ) as response:

                if response.status_code != 200:

                    return (
                        response.status_code,
                        None,
                        response.headers.get(
                            "Retry-After"
                        )
                    )

                buffer = bytearray()

                async for chunk in (
                    response.aiter_bytes()
                ):

                    buffer.extend(chunk)

                    if len(buffer) > (
                        MAX_RESPONSE_BYTES
                    ):

                        raise GeminiProtocolError(
                            "Gemini response is too large."
                        )

                return (
                    response.status_code,
                    buffer,
                    None
                )

        try:

            async with httpx.AsyncClient(

                timeout=(
                    self.config.timeout_seconds
                ),

                transport=self._transport,

                follow_redirects=False,

                trust_env=False

            ) as client:

                for attempt in range(
                    max_attempts
                ):

                    remaining = (
                        deadline - time.monotonic()
                    )

                    if remaining <= 0:

                        raise GeminiRequestError(
                            "Gemini request timed out."
                        )

                    status_code, buffer, retry_after = (
                        await asyncio.wait_for(

                            request_once(client),

                            timeout=min(
                                remaining,
                                self.config.timeout_seconds
                            )
                        )
                    )

                    if status_code == 200:

                        break

                    if (
                        status_code in (
                            502,
                            503,
                            504
                        )

                        and attempt < max_attempts - 1
                    ):

                        delay = 2 ** (
                            attempt + 1
                        )

                        if retry_after is not None:

                            try:

                                requested_delay = int(
                                    retry_after
                                )

                                if requested_delay >= 0:

                                    delay = max(
                                        delay,
                                        requested_delay
                                    )

                            except ValueError:

                                pass

                        if (

                            delay > 10

                            or time.monotonic() + delay
                            >= deadline
                        ):

                            raise GeminiRequestError(

                                "Gemini is temporarily "
                                "unavailable. Retry later.",

                                status_code=status_code
                            )

                        print(
                            f"Gemini HTTP {status_code}. "
                            f"Retrying in {delay} seconds "
                            f"({attempt + 2}/{max_attempts})..."
                        )

                        await asyncio.sleep(
                            delay
                        )

                        continue

                    raise GeminiRequestError(

                        f"Gemini API request failed. "
                        f"HTTP {status_code}.",

                        status_code=status_code
                    )

        except asyncio.TimeoutError:

            raise GeminiRequestError(
                "Gemini request timed out."
            ) from None

        except httpx.HTTPError:

            raise GeminiRequestError(
                "Gemini API connection failed."
            ) from None

        try:

            result = json.loads(
                buffer
            )

        except (
            ValueError,
            UnicodeError
        ) as error:

            raise GeminiProtocolError(
                "Gemini returned invalid JSON."
            ) from error

        return parse_gemini_response(

            result,

            {
                definition.name
                for definition in tool_definitions
            }
        )
