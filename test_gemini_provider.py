
import json
import unittest

from unittest.mock import AsyncMock, patch

import httpx

from app.ai_config import AIConfig

from app.agent_mcp_client import MCPToolDefinition

from app.gemini_provider import (
    GeminiProvider,
    GeminiProviderError,
    GeminiProtocolError,
    GeminiRequestError
)


class TestGeminiProvider(unittest.IsolatedAsyncioTestCase):

    def setUp(self):

        self.config = AIConfig(
            provider="gemini",
            model="gemini-3.5-flash-lite",
            api_key="isolated-test-key",
            timeout_seconds=15,
            max_output_tokens=2048,
            max_tool_rounds=10
        )

        self.tool = MCPToolDefinition(
            name="search_restaurants",
            description="Search restaurants",
            input_schema={
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string"
                    }
                },
                "required": ["city"],
                "additionalProperties": False
            },
            output_schema={
                "type": "object"
            }
        )

        self.contents = [
            {
                "role": "user",
                "parts": [
                    {
                        "text": "Find restaurants in Delhi."
                    }
                ]
            }
        ]

        self.requests = []


    def response_payload(
        self,
        parts,
        finish_reason="STOP"
    ):

        return {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": parts
                    },
                    "finishReason": finish_reason
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 20,
                "candidatesTokenCount": 10,
                "totalTokenCount": 30
            },
            "modelVersion": "gemini-3.5-flash-lite"
        }


    def make_provider(
        self,
        payload=None,
        status_code=200
    ):

        def handler(request):

            self.requests.append(request)

            return httpx.Response(
                status_code,
                json=payload if payload is not None else {}
            )

        return GeminiProvider(
            config=self.config,
            transport=httpx.MockTransport(handler)
        )


    async def generate(
        self,
        provider,
        force_tool_name=None
    ):

        return await provider.generate(
            contents=self.contents,
            system_instruction=(
                "You are Twiggy Genie."
            ),
            tool_definitions=[self.tool],
            force_tool_name=force_tool_name
        )


    # ==========================================
    # RESPONSE GENERATION
    # ==========================================

    async def test_text_response(self):

        provider = self.make_provider(
            self.response_payload([
                {
                    "text": "Here are your options."
                }
            ])
        )

        response = await self.generate(provider)

        self.assertEqual(
            response.text,
            "Here are your options."
        )

        self.assertEqual(
            len(response.function_calls),
            0
        )


    async def test_token_usage(self):

        provider = self.make_provider(
            self.response_payload([
                {"text": "Hello"}
            ])
        )

        response = await self.generate(provider)

        self.assertEqual(
            response.usage.input_tokens,
            20
        )

        self.assertEqual(
            response.usage.output_tokens,
            10
        )

        self.assertEqual(
            response.usage.total_tokens,
            30
        )


    # ==========================================
    # FUNCTION CALLING
    # ==========================================

    async def test_valid_function_call(self):

        provider = self.make_provider(
            self.response_payload([
                {
                    "functionCall": {
                        "name": "search_restaurants",
                        "args": {
                            "city": "Delhi"
                        }
                    }
                }
            ])
        )

        response = await self.generate(provider)

        self.assertEqual(
            len(response.function_calls),
            1
        )

        call = response.function_calls[0]

        self.assertEqual(
            call.name,
            "search_restaurants"
        )

        self.assertEqual(
            call.arguments,
            {"city": "Delhi"}
        )


    async def test_multiple_function_calls(self):

        provider = self.make_provider(
            self.response_payload([
                {
                    "functionCall": {
                        "name": "search_restaurants",
                        "args": {
                            "city": "Delhi"
                        }
                    }
                },
                {
                    "functionCall": {
                        "name": "search_restaurants",
                        "args": {
                            "city": "Mumbai"
                        }
                    }
                }
            ])
        )

        response = await self.generate(provider)

        self.assertEqual(
            len(response.function_calls),
            2
        )

        self.assertEqual(
            response.function_calls[0].arguments,
            {"city": "Delhi"}
        )

        self.assertEqual(
            response.function_calls[1].arguments,
            {"city": "Mumbai"}
        )


    async def test_unknown_function_rejected(self):

        provider = self.make_provider(
            self.response_payload([
                {
                    "functionCall": {
                        "name": "delete_database",
                        "args": {}
                    }
                }
            ])
        )

        with self.assertRaises(GeminiProviderError):

            await self.generate(provider)


    async def test_invalid_function_arguments(self):

        provider = self.make_provider(
            self.response_payload([
                {
                    "functionCall": {
                        "name": "search_restaurants",
                        "args": "invalid arguments"
                    }
                }
            ])
        )

        with self.assertRaises(GeminiProviderError):

            await self.generate(provider)


    async def test_thought_signature_preserved(self):

        part = {
            "functionCall": {
                "name": "search_restaurants",
                "args": {
                    "city": "Delhi"
                }
            },
            "thoughtSignature": "dGVzdC1zaWduYXR1cmU="
        }

        provider = self.make_provider(
            self.response_payload([part])
        )

        response = await self.generate(provider)

        self.assertEqual(
            response.model_content["parts"][0][
                "thoughtSignature"
            ],
            part["thoughtSignature"]
        )


    # ==========================================
    # REQUEST SECURITY
    # ==========================================

    async def test_secure_api_request(self):

        provider = self.make_provider(
            self.response_payload([
                {"text": "Hello"}
            ])
        )

        await self.generate(provider)

        request = self.requests[0]

        self.assertEqual(
            request.method,
            "POST"
        )

        self.assertEqual(
            request.url.scheme,
            "https"
        )

        self.assertEqual(
            request.url.host,
            "generativelanguage.googleapis.com"
        )

        self.assertEqual(
            request.headers["x-goog-api-key"],
            self.config.api_key
        )

        self.assertNotIn(
            self.config.api_key,
            str(request.url)
        )

        self.assertNotIn(
            self.config.api_key,
            request.content.decode("utf-8")
        )


    async def test_tool_declaration(self):

        provider = self.make_provider(
            self.response_payload([
                {"text": "Hello"}
            ])
        )

        await self.generate(provider)

        payload = json.loads(
            self.requests[0].content
        )

        declarations = payload["tools"][0][
            "functionDeclarations"
        ]

        self.assertEqual(
            len(declarations),
            1
        )

        self.assertEqual(
            declarations[0]["name"],
            "search_restaurants"
        )

        self.assertFalse(
            declarations[0][
                "parametersJsonSchema"
            ]["additionalProperties"]
        )


    async def test_forced_function_call_configuration(self):

        provider = self.make_provider(
            self.response_payload([
                {
                    "functionCall": {
                        "name": "search_restaurants",
                        "args": {
                            "city": "Delhi"
                        }
                    }
                }
            ])
        )

        await self.generate(
            provider,
            force_tool_name="search_restaurants"
        )

        payload = json.loads(
            self.requests[0].content
        )

        configuration = payload["toolConfig"][
            "functionCallingConfig"
        ]

        self.assertEqual(
            configuration["mode"],
            "ANY"
        )

        self.assertEqual(
            configuration["allowedFunctionNames"],
            ["search_restaurants"]
        )


    # ==========================================
    # PROTOCOL ERROR HANDLING
    # ==========================================

    async def test_empty_candidates_rejected(self):

        provider = self.make_provider({
            "candidates": []
        })

        with self.assertRaises(GeminiProviderError):

            await self.generate(provider)


    async def test_truncated_response_rejected(self):

        provider = self.make_provider(
            self.response_payload(
                [{"text": "Incomplete answer"}],
                finish_reason="MAX_TOKENS"
            )
        )

        with self.assertRaises(GeminiProviderError):

            await self.generate(provider)


    async def test_safety_blocked_response(self):

        provider = self.make_provider(
            self.response_payload(
                [],
                finish_reason="SAFETY"
            )
        )

        with self.assertRaises(GeminiProviderError):

            await self.generate(provider)


    # ==========================================
    # HTTP ERROR HANDLING
    # ==========================================

    async def test_http_400_not_retried(self):

        provider = self.make_provider(
            {
                "error": {
                    "code": 400,
                    "status": "INVALID_ARGUMENT"
                }
            },
            status_code=400
        )

        with self.assertRaises(GeminiRequestError):

            await self.generate(provider)

        self.assertEqual(
            len(self.requests),
            1
        )


    async def test_http_401_not_retried(self):

        provider = self.make_provider(
            {
                "error": {
                    "code": 401,
                    "status": "UNAUTHENTICATED"
                }
            },
            status_code=401
        )

        with self.assertRaises(GeminiRequestError):

            await self.generate(provider)

        self.assertEqual(
            len(self.requests),
            1
        )


    async def test_http_429_not_retried(self):

        provider = self.make_provider(
            {
                "error": {
                    "code": 429,
                    "status": "RESOURCE_EXHAUSTED"
                }
            },
            status_code=429
        )

        with self.assertRaises(GeminiRequestError):

            await self.generate(provider)

        self.assertEqual(
            len(self.requests),
            1
        )


    async def test_http_503_recovery(self):

        def handler(request):

            self.requests.append(request)

            if len(self.requests) == 1:

                return httpx.Response(
                    503,
                    json={
                        "error": {
                            "code": 503,
                            "status": "UNAVAILABLE"
                        }
                    }
                )

            return httpx.Response(
                200,
                json=self.response_payload([
                    {"text": "Recovered successfully."}
                ])
            )

        provider = GeminiProvider(
            config=self.config,
            transport=httpx.MockTransport(handler)
        )

        with patch(
            "app.gemini_provider.asyncio.sleep",
            new_callable=AsyncMock
        ):

            response = await self.generate(provider)

        self.assertEqual(
            len(self.requests),
            2
        )

        self.assertEqual(
            response.text,
            "Recovered successfully."
        )


    async def test_http_503_retry_limit(self):

        provider = self.make_provider(
            {
                "error": {
                    "code": 503,
                    "status": "UNAVAILABLE"
                }
            },
            status_code=503
        )

        with patch(
            "app.gemini_provider.asyncio.sleep",
            new_callable=AsyncMock
        ):

            with self.assertRaises(GeminiRequestError):

                await self.generate(provider)

        self.assertEqual(
            len(self.requests),
            3
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
