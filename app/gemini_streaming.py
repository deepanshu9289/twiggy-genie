"""Real Gemini SSE transport. Never forward raw model content to a customer."""
import asyncio
import json
import math
import time
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import replace

import httpx
from app.gemini_provider import (
    GEMINI_API_BASE, MAX_RESPONSE_BYTES, GeminiProtocolError, GeminiRequestError,
    encode_json, parse_gemini_response,
)

# Only trusted server tasks set this observer. It receives progress counters,
# never generated text, arguments, thought parts, signatures or credentials.
MODEL_STREAM_OBSERVER = ContextVar("twiggy_model_stream_observer", default=None)
MAX_STREAM_FRAMES = 4096


class SSEDecoder:
    def __init__(self):
        self.pending = bytearray()
        self.data_lines = []
        self.size = 0

    def _line(self, raw):
        if raw.endswith(b"\r"):
            raw = raw[:-1]
        if not raw:
            if self.data_lines:
                data = b"\n".join(self.data_lines)
                self.data_lines.clear()
                return data
            return None
        if raw.startswith(b":"):
            return None
        field, _, value = raw.partition(b":")
        if field == b"data":
            self.data_lines.append(value[1:] if value.startswith(b" ") else value)
        elif field == b"event" and value.strip() == b"error":
            raise GeminiProtocolError("Gemini streaming error event.")
        return None

    def feed(self, chunk):
        self.size += len(chunk)
        if self.size > MAX_RESPONSE_BYTES:
            raise GeminiProtocolError("Gemini streamed response is too large.")
        self.pending.extend(chunk)
        # Split once per network chunk to avoid quadratic buffer slicing.
        lines = self.pending.split(b"\n")
        self.pending = bytearray(lines.pop())
        for line in lines:
            value = self._line(bytes(line))
            if value is not None:
                yield value

    def finish(self):
        if self.pending:
            value = self._line(bytes(self.pending))
            self.pending.clear()
            if value is not None:
                yield value
        value = self._line(b"")
        if value is not None:
            yield value


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate streamed JSON field.")
        result[key] = value
    return result


def reject_nonfinite_constant(value):
    raise ValueError("Non-finite streamed JSON constant.")


def finite_json_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite streamed JSON number.")
    return number


class StreamAccumulator:
    def __init__(self):
        self.parts = []
        self.finish_reason = None
        self.model_version = None
        self.usage = None
        self.frames = 0
        self.done_marker = False

    def add(self, data):
        if data == b"[DONE]":
            if self.finish_reason != "STOP" or self.done_marker:
                raise GeminiProtocolError("Incomplete Gemini stream.")
            self.done_marker = True
            return False
        if self.done_marker:
            raise GeminiProtocolError("Unexpected data after Gemini stream end.")
        self.frames += 1
        if self.frames > MAX_STREAM_FRAMES:
            raise GeminiProtocolError("Too many Gemini streaming frames.")
        try:
            payload = json.loads(
                data.decode("utf-8"),
                object_pairs_hook=reject_duplicate_keys,
                parse_constant=reject_nonfinite_constant,
                parse_float=finite_json_float,
            )
        except (ValueError, UnicodeError, RecursionError):
            raise GeminiProtocolError("Invalid Gemini SSE JSON.") from None
        if not isinstance(payload, dict) or "error" in payload:
            raise GeminiProtocolError("Invalid Gemini streaming response.")
        feedback = payload.get("promptFeedback", {})
        if not isinstance(feedback, dict) or feedback.get("blockReason") not in (None, "", "BLOCK_REASON_UNSPECIFIED"):
            raise GeminiProtocolError("Gemini blocked generation.")
        if "usageMetadata" in payload:
            usage = payload["usageMetadata"]
            if not isinstance(usage, dict):
                raise GeminiProtocolError("Invalid Gemini streaming usage.")
            # Streaming metadata is cumulative, not an independent token bill.
            self.usage = {**(self.usage or {}), **usage}
        if isinstance(payload.get("modelVersion"), str):
            if self.model_version is not None and self.model_version != payload["modelVersion"]:
                raise GeminiProtocolError("Gemini model changed within a stream.")
            self.model_version = payload["modelVersion"]
        candidates = payload.get("candidates", [])
        if not isinstance(candidates, list) or len(candidates) > 1:
            raise GeminiProtocolError("Unexpected Gemini streaming candidates.")
        if not candidates:
            return True
        candidate = candidates[0]
        if not isinstance(candidate, dict) or candidate.get("index", 0) != 0:
            raise GeminiProtocolError("Unexpected Gemini streaming candidate.")
        reason = candidate.get("finishReason")
        if reason not in (None, "", "FINISH_REASON_UNSPECIFIED", "STOP"):
            raise GeminiProtocolError("Gemini streamed generation did not finish successfully.")
        content = candidate.get("content")
        if content is not None:
            if not isinstance(content, dict) or content.get("role", "model") != "model":
                raise GeminiProtocolError("Invalid Gemini streaming role.")
            parts = content.get("parts", [])
            if not isinstance(parts, list):
                raise GeminiProtocolError("Invalid Gemini streaming content.")
            if self.finish_reason is not None and parts:
                raise GeminiProtocolError("Unexpected model content after STOP.")
            for part in parts:
                if not isinstance(part, dict):
                    raise GeminiProtocolError("Invalid Gemini streaming part.")
                if "thought" in part and type(part["thought"]) is not bool:
                    raise GeminiProtocolError("Invalid streamed thought flag.")
                if "text" in part and not isinstance(part["text"], str):
                    raise GeminiProtocolError("Invalid streamed text part.")
                call = part.get("functionCall")
                # Do not enable or execute incremental function arguments.
                # A whole functionCall is required before the existing parser.
                if (part.get("willContinue") or
                    (isinstance(call, dict) and (call.get("willContinue") or "partialArgs" in call))):
                    raise GeminiProtocolError("Incomplete streamed function arguments.")
                # Signed parts are immutable and retained in their original order.
                # Unsigned adjacent plain text fragments may be joined safely.
                prev = self.parts[-1] if self.parts else None
                plain = {"text", "thought"}
                if (isinstance(prev, dict) and set(prev) <= plain and set(part) <= plain
                        and isinstance(prev.get("text"), str) and isinstance(part.get("text"), str)
                        and prev.get("thought", False) == part.get("thought", False)):
                    prev["text"] += part["text"]
                else:
                    self.parts.append(deepcopy(part))
        if reason == "STOP":
            self.finish_reason = "STOP"
        return True

    def response(self, tool_names):
        if self.finish_reason != "STOP":
            raise GeminiProtocolError("Incomplete Gemini stream: missing STOP.")
        payload = {"candidates": [{"finishReason": "STOP",
                                  "content": {"role": "model", "parts": self.parts}}]}
        if self.usage is not None:
            payload["usageMetadata"] = self.usage
        if self.model_version is not None:
            payload["modelVersion"] = self.model_version
        result = parse_gemini_response(payload, tool_names)
        # No invented newlines between provider text deltas. Thoughts omitted.
        text = "".join(p["text"] for p in self.parts if p.get("thought") is not True
                       and isinstance(p.get("text"), str)).strip()
        return replace(result, text=text)


async def stream_generate(provider, observer, contents, system_instruction, tool_definitions,
                          force_tool_name=None):
    definitions = list(tool_definitions)
    payload = provider.build_request(contents, system_instruction, definitions, force_tool_name)
    encoded = encode_json(payload)
    url = GEMINI_API_BASE + provider.config.model + ":streamGenerateContent?alt=sse"
    headers = {"x-goog-api-key": provider.config.api_key, "Content-Type": "application/json",
               "Accept": "text/event-stream"}
    deadline = time.monotonic() + min(90, provider.config.timeout_seconds * 2)
    observer("start", 0)

    async def request_once(client):
        async with client.stream("POST", url, headers=headers, content=encoded) as response:
            if response.status_code != 200:
                return response.status_code, response.headers.get("Retry-After"), None
            if not response.headers.get("content-type", "").lower().startswith("text/event-stream"):
                raise GeminiProtocolError("Gemini did not return SSE content.")
            decoder = SSEDecoder()
            accumulator = StreamAccumulator()
            async for chunk in response.aiter_bytes():
                for frame in decoder.feed(chunk):
                    if accumulator.add(frame):
                        observer("receiving", accumulator.frames)
            for frame in decoder.finish():
                if accumulator.add(frame):
                    observer("receiving", accumulator.frames)
            result = accumulator.response({d.name for d in definitions})
            observer("complete", accumulator.frames)
            return 200, None, result

    try:
        async with httpx.AsyncClient(timeout=provider.config.timeout_seconds, transport=provider._transport,
                                     follow_redirects=False, trust_env=False) as client:
            for attempt in range(3):
                remaining = deadline-time.monotonic()
                if remaining <= 0:
                    raise GeminiRequestError("Gemini stream timed out.")
                status, retry_after, result = await asyncio.wait_for(request_once(client),
                                          timeout=min(remaining,provider.config.timeout_seconds))
                if status == 200:
                    return result
                if status not in (502,503,504) or attempt == 2:
                    raise GeminiRequestError("Gemini streaming request failed.", status_code=status)
                delay = 2**(attempt+1)
                try:
                    delay=max(delay,int(retry_after or 0))
                except ValueError:
                    pass
                if delay>10 or time.monotonic()+delay>=deadline:
                    raise GeminiRequestError("Gemini streaming service unavailable.",status_code=status)
                await asyncio.sleep(delay)
    except asyncio.TimeoutError:
        raise GeminiRequestError("Gemini stream timed out.") from None
    except httpx.HTTPError:
        # Never retry a partially received generation or a disconnected stream.
        raise GeminiRequestError("Gemini streaming connection failed.") from None


async def generate_for_agent(provider, **kwargs):
    observer = MODEL_STREAM_OBSERVER.get()
    if observer is None:
        return await provider.generate(**kwargs)
    return await stream_generate(provider,observer,**kwargs)
