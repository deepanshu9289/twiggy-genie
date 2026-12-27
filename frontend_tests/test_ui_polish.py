"""Step 20.3.1 UI presentation and fixed asset route tests."""
import unittest
from fastapi.testclient import TestClient
from app.api import app

class TestUIPolish(unittest.TestCase):
    def test_password_controls(self):
        client=TestClient(app)
        self.addCleanup(client.close)
        page=client.get("/ui").text
        self.assertIn('id="password-toggle"',page)
        self.assertIn('id="password-rules"',page)
        self.assertIn('aria-label="Show password"',page)
        script=client.get("/ui/app.js").text
        self.assertIn("This email is already registered",script)
        self.assertIn("passwordRequirements(password).every(Boolean)",script)

    def test_photo_asset(self):
        client=TestClient(app)
        self.addCleanup(client.close)
        photo=client.get("/ui/food-catalog.webp")
        self.assertEqual(photo.status_code,200)
        self.assertIn("image/webp",photo.headers["content-type"])
        self.assertEqual(photo.content[:4],b"RIFF")
        self.assertEqual(photo.content[8:12],b"WEBP")
        self.assertEqual(photo.headers["x-content-type-options"],"nosniff")

    def test_scroll_layout(self):
        client=TestClient(app)
        self.addCleanup(client.close)
        css=client.get("/ui/styles.css").text
        self.assertIn(".commerce-panel>*{flex:0 0 auto",css)
        self.assertIn(".dashboard-hero{min-height:235px",css)
