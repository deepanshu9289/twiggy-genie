"""Fixed same-origin asset routes for the complete photo catalog."""
import unittest
from fastapi.testclient import TestClient
from app.api import app

class TestFullDishPhotos(unittest.TestCase):
    def test_all_four_photo_routes(self):
        with TestClient(app) as client:
            for index in range(1,5):
                with self.subTest(index=index):
                    reply=client.get(f"/ui/food-catalog-{index}.png")
                    self.assertEqual(reply.status_code,200)
                    self.assertIn("image/png",reply.headers["content-type"])
                    self.assertEqual(reply.content[:8],b"\x89PNG\r\n\x1a\n")
                    self.assertEqual(reply.headers["x-content-type-options"],"nosniff")
                    self.assertEqual(reply.headers["cache-control"],"no-store")
