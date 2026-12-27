"""Frontend mount, content and response-header tests; never touch customer data."""
import unittest
from fastapi.testclient import TestClient
from app.api import app


class TestFrontendShell(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(app)
        self.addCleanup(self.client.close)

    def test_frontend_index(self):
        for url in ("/ui","/ui/"):
            with self.subTest(url=url):
                response=self.client.get(url)
                self.assertEqual(response.status_code,200)
                self.assertIn("text/html",response.headers["content-type"])
                self.assertIn("Twiggy Genie",response.text)
                self.assertIn('/ui/app.js',response.text)

    def test_frontend_assets(self):
        for url,mime in (("/ui/styles.css","text/css"),("/ui/app.js","application/javascript"),("/ui/stream.js","application/javascript")):
            with self.subTest(url=url):
                response=self.client.get(url)
                self.assertEqual(response.status_code,200)
                self.assertIn(mime,response.headers["content-type"])
                self.assertTrue(response.content)

    def test_private_headers_and_strict_csp(self):
        for url in ("/ui","/ui/app.js","/ui/stream.js","/ui/styles.css"):
            with self.subTest(url=url):
                response=self.client.get(url)
                self.assertEqual(response.headers["cache-control"],"no-store")
                self.assertEqual(response.headers["x-frame-options"],"DENY")
                self.assertEqual(response.headers["x-content-type-options"],"nosniff")
                csp=response.headers["content-security-policy"]
                self.assertIn("connect-src 'self'",csp)
                self.assertNotIn("unsafe-inline",csp)
                self.assertNotIn("unsafe-eval",csp)

    def test_no_arbitrary_asset_path(self):
        for name in (".env","security.py","index.html","package.json"):
            response=self.client.get("/ui/"+name,follow_redirects=False)
            self.assertNotEqual(response.status_code,200)

    def test_existing_openapi_not_replaced(self):
        response=self.client.get("/openapi.json")
        self.assertEqual(response.status_code,200)
        paths=response.json()["paths"]
        self.assertIn("/auth/login",paths)
        self.assertIn("/api/agent/conversations/{conversation_id}/messages/stream",paths)
        self.assertNotIn("/ui",paths)

    def test_no_client_storage_or_dangerous_html_rendering(self):
        script=self.client.get("/ui/app.js").text
        for forbidden in ("localStorage","sessionStorage","innerHTML","insertAdjacentHTML","eval("):
            self.assertNotIn(forbidden,script)
        self.assertIn("textContent",script)
        self.assertIn("client_request_id:p.key",script)
        self.assertIn("after_sequence=",script)


if __name__=="__main__":
    unittest.main(verbosity=2)
