"""UI contract; no account deletion or database write."""
import unittest
from fastapi.testclient import TestClient
from app.api import app
class TestAccountSettingsUI(unittest.TestCase):
    def test_settings_route_and_protection(self):
        c=TestClient(app);self.addCleanup(c.close)
        self.assertIn('data-section="settings"',c.get("/ui").text)
        path=c.get("/openapi.json").json()["paths"]["/auth/account/delete"]["post"]
        self.assertTrue(path["security"])
