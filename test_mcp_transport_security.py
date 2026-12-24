
import time
import unittest

import jwt

from fastapi.testclient import TestClient

from app.api import app

from app.database import get_connection

from app.security import JWT_SECRET_KEY

from app.mcp_security import (
    create_mcp_access_token,
    MCP_RESOURCE_URL
)

from test_order_preview import (
    OrderPreviewFixture
)


class TestMCPTransportSecurity(
    OrderPreviewFixture,
    unittest.TestCase
):

    def create_client(self):

        return TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            follow_redirects=False
        )

    def headers(self, token):

        return {
            "Authorization": f"Bearer {token}",
            "Accept": (
                "application/json, text/event-stream"
            ),
            "Content-Type": "application/json"
        }

    def initialize_payload(self):

        return {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {
                    "name": "MCP Security Regression",
                    "version": "1.0.0"
                }
            }
        }

    def request(
        self,
        token,
        additional_headers=None
    ):

        headers = self.headers(token)

        if additional_headers:

            headers.update(
                additional_headers
            )

        with self.create_client() as client:

            return client.post(
                "/mcp",
                headers=headers,
                json=self.initialize_payload()
            )

    def modify_signed_token(
        self,
        **changes
    ):

        original_token = (
            create_mcp_access_token(
                self.user_id
            )
        )

        payload = jwt.decode(
            original_token,
            options={
                "verify_signature": False
            }
        )

        payload.update(changes)

        return jwt.encode(
            payload,
            JWT_SECRET_KEY,
            algorithm="HS256"
        )

    # ======================================
    # DNS REBINDING PROTECTION
    # ======================================

    def test_untrusted_host_rejected(self):

        token = create_mcp_access_token(
            self.user_id
        )

        response = self.request(
            token,
            {
                "Host": "untrusted.example"
            }
        )

        self.assertEqual(
            response.status_code,
            421
        )

    def test_untrusted_origin_rejected(self):

        token = create_mcp_access_token(
            self.user_id
        )

        response = self.request(
            token,
            {
                "Origin": "https://untrusted.example"
            }
        )

        self.assertEqual(
            response.status_code,
            403
        )

    # ======================================
    # CONTENT TYPE PROTECTION
    # ======================================

    def test_invalid_content_type_rejected(self):

        token = create_mcp_access_token(
            self.user_id
        )

        response = self.request(
            token,
            {
                "Content-Type": "text/plain"
            }
        )

        self.assertEqual(
            response.status_code,
            400
        )

    # ======================================
    # MCP TOKEN SECURITY
    # ======================================

    def test_expired_token_rejected(self):

        now = int(time.time())

        token = self.modify_signed_token(
            iat=now - 3600,
            exp=now - 60
        )

        response = self.request(token)

        self.assertEqual(
            response.status_code,
            401
        )

    def test_wrong_audience_rejected(self):

        token = self.modify_signed_token(
            aud="https://untrusted.example/mcp"
        )

        response = self.request(token)

        self.assertEqual(
            response.status_code,
            401
        )

    def test_tampered_signature_rejected(self):

        token = create_mcp_access_token(
            self.user_id
        )

        header, payload, signature = (
            token.split(".")
        )

        replacement = (
            "A"
            if signature[0] != "A"
            else "B"
        )

        modified_signature = (
            replacement + signature[1:]
        )

        tampered_token = ".".join([
            header,
            payload,
            modified_signature
        ])

        response = self.request(
            tampered_token
        )

        self.assertEqual(
            response.status_code,
            401
        )

    # ======================================
    # ACCOUNT REVOCATION
    # ======================================

    def test_inactive_customer_token_rejected(self):

        token = create_mcp_access_token(
            self.user_id
        )

        conn = get_connection()

        try:

            conn.execute(
                """
                UPDATE users
                SET is_active = 0
                WHERE id = ?
                """,
                (self.user_id,)
            )

            conn.commit()

        finally:

            conn.close()

        response = self.request(token)

        self.assertEqual(
            response.status_code,
            401
        )

    # ======================================
    # PRIVATE RESPONSE CACHING
    # ======================================

    def test_authenticated_response_not_cached(self):

        token = create_mcp_access_token(
            self.user_id
        )

        response = self.request(token)

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertIn(
            "no-store",
            response.headers.get(
                "Cache-Control",
                ""
            )
        )

    # ======================================
    # PROTECTED RESOURCE METADATA
    # ======================================

    def test_protected_resource_metadata(self):

        with self.create_client() as client:

            response = client.get(
                "/.well-known/oauth-protected-resource/mcp"
            )

            self.assertEqual(
                response.status_code,
                200,
                response.text
            )

            metadata = response.json()

            self.assertEqual(
                str(metadata["resource"]),
                str(MCP_RESOURCE_URL)
            )


if __name__ == "__main__":

    unittest.main(verbosity=2)
