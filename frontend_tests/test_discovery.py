"""Step 20.3 frontend routing and security contract; no database writes."""
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.api import app

ROOT = Path(__file__).resolve().parents[1]

class TestDiscovery(unittest.TestCase):
    def test_discovery_menu(self):
        with TestClient(app) as client:
            response=client.get("/ui")
            self.assertEqual(response.status_code,200)
            self.assertIn('data-section="discover"',response.text)
            self.assertIn('data-section="explore"',response.text)
    def test_personalization_contract(self):
        with TestClient(app) as client:
            paths=client.get("/openapi.json").json()["paths"]
            self.assertTrue(paths["/profile/recommendations"]["post"]["security"])
            self.assertTrue(paths["/profile/context"]["get"]["security"])
    def test_discovery_does_not_use_unpersonalized_search_or_order_calls(self):
        script=(ROOT/"frontend/app.js").read_text(encoding="utf-8").split("// TWIGGY DISCOVERY START")[1].split("// TWIGGY DISCOVERY END")[0]
        self.assertIn('api("/profile/recommendations",{method:"POST",body})',script)
        for forbidden in ("/dishes/search","/orders/place","/cart/items","fetch(","localStorage","innerHTML"):
            self.assertNotIn(forbidden,script)
        self.assertIn("state.pending",script)
        self.assertIn("canUse(epoch)",script)
        self.assertIn("cross-contamination are not verified",script)

    def test_real_budget_cap_and_explicit_update(self):
        """Fresh synthetic database and actual authenticated recommendation API."""
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import app.database as database
        from app.user_service import register_user
        from app.security import create_access_token
        from seed_database import seed_database

        with TemporaryDirectory() as folder, patch.object(database,"DB_PATH",Path(folder)/"budget-test.db"):
            seed_database()
            user=register_user("Budget Test","budget-test@example.com","BudgetTest!2026")
            headers={"Authorization":"Bearer "+create_access_token(user["id"])}
            with TestClient(app) as client:
                saved=client.patch("/profile",headers=headers,json={"preferred_city":"Delhi","preferred_budget":0.01,"diet":"veg","allergens":["peanut"]})
                self.assertEqual(saved.status_code,200,saved.text)
                body={"query":"paneer","city":"Delhi","budget":300,"limit":10}
                before=client.post("/profile/recommendations",headers=headers,json=body)
                self.assertEqual(before.status_code,200,before.text)
                self.assertEqual(before.json()["preferences"]["budget"],0.01)
                self.assertEqual(before.json()["status"],"no_matches")
                updated=client.patch("/profile",headers=headers,json={"preferred_budget":300})
                self.assertEqual(updated.status_code,200,updated.text)
                self.assertEqual(updated.json()["diet"],"veg")
                self.assertEqual(updated.json()["allergens"],["peanut"])
                after=client.post("/profile/recommendations",headers=headers,json=body)
                self.assertEqual(after.status_code,200,after.text)
                self.assertEqual(after.json()["preferences"]["budget"],300)
                self.assertEqual(after.json()["status"],"success")
                self.assertGreater(len(after.json()["recommendations"]),0)
                for dish in after.json()["recommendations"]:
                    self.assertLessEqual(dish["price"],300)
                    self.assertEqual(dish["diet"],"veg")
                    self.assertTrue(dish["safety_checks"]["allergens"]["allowed"])
