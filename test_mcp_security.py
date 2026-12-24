
import asyncio
import unittest

import jwt

from fastapi.testclient import TestClient

from app.api import app

from app.security import (
    JWT_SECRET_KEY,
    JWT_ALGORITHM,
    create_access_token,
    decode_access_token
)

from app.transaction_manager import (
    database_transaction
)

from app.mcp_security import (
    create_mcp_access_token,
    decode_mcp_access_token,
    authenticate_mcp_token,
    TwiggyMCPTokenVerifier,
    get_verified_mcp_user_id,
    MCPAuthenticationError,
    MCP_RESOURCE_URL,
    MCP_SCOPE
)

from test_order_preview import OrderPreviewFixture


class TestMCPSecurity(
    OrderPreviewFixture,
    unittest.TestCase
):

    def create_modified_token(self, changes):

        token = create_mcp_access_token(
            self.user_id
        )

        payload = decode_mcp_access_token(
            token
        )

        payload.update(changes)

        return jwt.encode(
            payload,
            JWT_SECRET_KEY,
            algorithm=JWT_ALGORITHM
        )

    def test_valid_mcp_token(self):

        token = create_mcp_access_token(
            self.user_id
        )

        payload = decode_mcp_access_token(
            token
        )

        self.assertEqual(
            payload["sub"],
            self.user_id
        )

        self.assertEqual(
            payload["aud"],
            MCP_RESOURCE_URL
        )

    def test_normal_jwt_rejected_by_mcp(self):

        token = create_access_token(
            self.user_id
        )

        self.assertIsNone(
            decode_mcp_access_token(token)
        )

    def test_mcp_jwt_rejected_by_normal_auth(self):

        token = create_mcp_access_token(
            self.user_id
        )

        self.assertIsNone(
            decode_access_token(token)
        )

    def test_wrong_audience(self):

        token = self.create_modified_token({
            "aud": "https://invalid.example/mcp"
        })

        self.assertIsNone(
            decode_mcp_access_token(token)
        )

    def test_wrong_issuer(self):

        token = self.create_modified_token({
            "iss": "https://invalid.example/"
        })

        self.assertIsNone(
            decode_mcp_access_token(token)
        )

    def test_wrong_scope(self):

        token = self.create_modified_token({
            "scope": "unauthorized"
        })

        self.assertIsNone(
            decode_mcp_access_token(token)
        )

    def test_wrong_token_type(self):

        token = self.create_modified_token({
            "type": "access"
        })

        self.assertIsNone(
            decode_mcp_access_token(token)
        )

    def test_expired_token(self):

        token = self.create_modified_token({
            "iat": 1,
            "exp": 2
        })

        self.assertIsNone(
            decode_mcp_access_token(token)
        )

    def test_modified_signature(self):

        token = create_mcp_access_token(
            self.user_id
        )

        header, payload, signature = (
            token.split(".")
        )

        replacement = (
            "A" if signature[0] != "A"
            else "B"
        )

        invalid_token = ".".join([
            header,
            payload,
            replacement + signature[1:]
        ])

        self.assertIsNone(
            decode_mcp_access_token(
                invalid_token
            )
        )

    def test_missing_required_claim(self):

        token = create_mcp_access_token(
            self.user_id
        )

        payload = decode_mcp_access_token(
            token
        )

        payload.pop("aud")

        invalid_token = jwt.encode(
            payload,
            JWT_SECRET_KEY,
            algorithm=JWT_ALGORITHM
        )

        self.assertIsNone(
            decode_mcp_access_token(
                invalid_token
            )
        )

    def test_inactive_user_token_rejected(self):

        token = create_mcp_access_token(
            self.user_id
        )

        with database_transaction(
            write=True
        ) as conn:

            conn.execute(
                """
                UPDATE users
                SET is_active = 0
                WHERE id = ?
                """,
                (self.user_id,)
            )

        self.assertIsNone(
            authenticate_mcp_token(token)
        )

    def test_customer_identity_isolation(self):

        first = create_mcp_access_token(
            self.user_id
        )

        second = create_mcp_access_token(
            self.other_user_id
        )

        self.assertEqual(
            authenticate_mcp_token(first)["sub"],
            self.user_id
        )

        self.assertEqual(
            authenticate_mcp_token(second)["sub"],
            self.other_user_id
        )

    def test_official_sdk_verifier(self):

        token = create_mcp_access_token(
            self.user_id
        )

        verifier = TwiggyMCPTokenVerifier()

        result = asyncio.run(
            verifier.verify_token(token)
        )

        self.assertIsNotNone(result)

        self.assertEqual(
            result.resource,
            MCP_RESOURCE_URL
        )

        self.assertIn(
            MCP_SCOPE,
            result.scopes
        )

    def test_sdk_verifier_rejects_invalid_token(self):

        verifier = TwiggyMCPTokenVerifier()

        result = asyncio.run(
            verifier.verify_token(
                "invalid-token"
            )
        )

        self.assertIsNone(result)

    def test_tool_without_auth_context(self):

        with self.assertRaises(
            MCPAuthenticationError
        ):

            asyncio.run(
                get_verified_mcp_user_id()
            )

    def test_token_endpoint_requires_auth(self):

        with TestClient(app) as client:

            response = client.post(
                "/auth/mcp-token"
            )

        self.assertEqual(
            response.status_code,
            401
        )

    def test_authenticated_token_endpoint(self):

        access_token = create_access_token(
            self.user_id
        )

        with TestClient(app) as client:

            response = client.post(
                "/auth/mcp-token",

                headers={
                    "Authorization": (
                        f"Bearer {access_token}"
                    )
                }
            )

        self.assertEqual(
            response.status_code,
            200
        )

        token = response.json()["token"]

        self.assertEqual(
            authenticate_mcp_token(token)["sub"],
            self.user_id
        )

        self.assertEqual(
            response.headers["Cache-Control"],
            "no-store"
        )

    def test_mcp_token_cannot_mint_another_token(self):

        token = create_mcp_access_token(
            self.user_id
        )

        with TestClient(app) as client:

            response = client.post(
                "/auth/mcp-token",

                headers={
                    "Authorization": f"Bearer {token}"
                }
            )

        self.assertEqual(
            response.status_code,
            401
        )


if __name__ == "__main__":

    unittest.main(verbosity=2)
