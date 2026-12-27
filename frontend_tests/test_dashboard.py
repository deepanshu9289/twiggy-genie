"""Read-only dashboard wiring and regression checks."""
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.api import app

ROOT = Path(__file__).resolve().parents[1]

class TestDashboard(unittest.TestCase):
    def test_menu_and_mount(self):
        with TestClient(app) as client:
            response = client.get("/ui")
            self.assertEqual(response.status_code, 200)
            for section in ("dashboard","chat","explore","cart","orders","profile","addresses"):
                self.assertIn('data-section="'+section+'"', response.text)
            self.assertIn('id="commerce-panel"',response.text)
    def test_contract_routes_present(self):
        with TestClient(app) as client:
            paths=client.get("/openapi.json").json()["paths"]
            for route in ("/profile/context","/profile/addresses","/cart","/orders","/restaurants"):
                self.assertIn("get",paths[route])
                if route!="/restaurants":
                    self.assertTrue(paths[route]["get"].get("security"))
    def test_read_only_dashboard_and_brand(self):
        script=(ROOT/"frontend/app.js").read_text(encoding="utf-8").split("// TWIGGY DASHBOARD START")[1].split("// TWIGGY DASHBOARD END")[0]
        self.assertNotIn('method:',script)
        self.assertNotIn('fetch(',script)
        self.assertIn('state.pending',script)
        self.assertIn('canUse(epoch)',script)
        self.assertIn('--green:#087f83',(ROOT/"frontend/styles.css").read_text(encoding="utf-8"))
