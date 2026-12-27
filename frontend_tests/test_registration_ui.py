"""Verification UI contract checks, no email or database writes."""
import unittest
from fastapi.testclient import TestClient
from app.api import app

class TestRegistrationUI(unittest.TestCase):
    def test_verification_form_and_api_contract(self):
        client=TestClient(app)
        self.addCleanup(client.close)
        html=client.get("/ui").text
        self.assertIn('id="verification-code"',html)
        self.assertIn('autocomplete="one-time-code"',html)
        paths=client.get("/openapi.json").json()["paths"]
        self.assertIn("202",paths["/auth/register"]["post"]["responses"])
        self.assertIn("201",paths["/auth/register/verify"]["post"]["responses"])
