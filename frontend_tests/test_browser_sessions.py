"""Isolated browser session tests. Never use the production customer database."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app import database
from app import browser_session_api as session_api
from app.browser_session_store import cookie_id
from app.security import create_access_token, decode_access_token

ORIGIN = "https://twiggy-test.example"
HEADERS = {"Origin":ORIGIN,"X-Twiggy-Browser":"1"}
COOKIE = "__Secure-twiggy-browser"

class TestBrowserSessions(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db=Path(directory.name)/"test.db"
        self.addCleanup(patch.stopall)
        patch.object(database,"DB_PATH",self.db).start()
        database.create_users_table()
        conn=database.get_connection()
        try:
            conn.executemany("INSERT INTO users(id,full_name,email,password_hash) VALUES (?,?,?,?)",
                [("u1","One","one@example.com","fixture"),("u2","Two","two@example.com","fixture")])
            conn.commit()
        finally:
            conn.close()
        patch.object(session_api,"MCP_PUBLIC_BASE_URL",ORIGIN).start()
        patch.object(session_api,"SECURE",True).start()
        patch.object(session_api,"COOKIE",COOKIE).start()
        patch.object(session_api,"authenticate_user",side_effect=lambda email,password:
            {"id":{"one@example.com":"u1","two@example.com":"u2"}[email]} if password=="synthetic" and email in ("one@example.com","two@example.com") else None).start()
        app=FastAPI()
        app.include_router(session_api.browser_session_router,prefix="/ui")
        self.app=app
        self.client=TestClient(app,base_url=ORIGIN)
        self.addCleanup(self.client.close)

    def post(self,route,client=None,**kwargs):
        return (client or self.client).post("/ui/session/"+route,headers=HEADERS,**kwargs)

    def login(self,client=None,email="one@example.com"):
        response=self.post("login",client,data={"username":email,"password":"synthetic"})
        self.assertEqual(response.status_code,200,response.text)
        return response

    def test_cookie_and_refresh(self):
        result=self.login()
        cookie=result.headers["set-cookie"].lower()
        for attribute in ("httponly","secure","samesite=strict","path=/ui/session"):
            self.assertIn(attribute,cookie)
        self.assertNotIn("domain=",cookie)
        self.assertEqual(result.headers["cache-control"],"no-store")
        secret=self.client.cookies.get(COOKIE)
        self.assertNotIn(secret,result.text)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT session_id FROM browser_sessions").fetchone()[0],cookie_id(secret))
        restored=self.post("restore")
        self.assertEqual(restored.status_code,200)
        self.assertEqual(decode_access_token(restored.json()["access_token"])["sub"],"u1")
        self.assertEqual(decode_access_token(restored.json()["access_token"])["exp"],decode_access_token(result.json()["access_token"])["exp"])

    def test_logout_revokes_cookie_and_previously_issued_bearer(self):
        token=self.login().json()["access_token"]
        secret=self.client.cookies.get(COOKIE)
        self.assertEqual(self.post("logout").json(),{"status":"signed_out"})
        self.assertIsNone(decode_access_token(token))
        self.assertEqual(self.post("restore").status_code,401)
        self.client.cookies.set(COOKIE,secret,path="/ui/session")
        self.assertEqual(self.post("restore").status_code,401)

    def test_expiry(self):
        token=self.login().json()["access_token"]
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE browser_sessions SET expires_at=0")
        self.assertIsNone(decode_access_token(token))
        self.assertEqual(self.post("restore").status_code,401)

    def test_deleted_user(self):
        token=self.login().json()["access_token"]
        conn=database.get_connection()
        try:
            conn.execute("DELETE FROM users WHERE id='u1'")
            conn.commit()
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM browser_sessions").fetchone()[0],0)
        finally:
            conn.close()
        self.assertIsNone(decode_access_token(token))
        self.assertEqual(self.post("restore").status_code,401)

    def test_isolation_and_existing_bearer(self):
        normal=create_access_token("u1")
        first=self.login().json()["access_token"]
        with TestClient(self.app,base_url=ORIGIN) as other:
            second=self.login(other,"two@example.com").json()["access_token"]
            self.assertEqual(decode_access_token(second)["sub"],"u2")
            self.post("logout")
            self.assertIsNone(decode_access_token(first))
            self.assertEqual(decode_access_token(second)["sub"],"u2")
            self.assertEqual(decode_access_token(normal)["sub"],"u1")
            self.assertEqual(self.post("restore",other).status_code,200)

    def test_origin_and_missing_session(self):
        for route in ("restore","logout","login"):
            response=self.client.post("/ui/session/"+route,headers={"Origin":"https://evil.example","X-Twiggy-Browser":"1"},
                data={"username":"one@example.com","password":"synthetic"})
            self.assertEqual(response.status_code,403)
        self.assertEqual(self.client.post("/ui/session/restore",headers={"Origin":ORIGIN}).status_code,403)
        self.assertEqual(self.post("restore").status_code,401)

    def test_relogin_revokes_previous_session(self):
        previous=self.login().json()["access_token"]
        new=self.login(email="two@example.com").json()["access_token"]
        self.assertIsNone(decode_access_token(previous))
        self.assertEqual(decode_access_token(new)["sub"],"u2")

if __name__=="__main__":
    unittest.main(verbosity=2)
