"""Isolated registration integration tests. No real email or customer data."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import database
from app.api import app
from app import registration_verification as rv
from app.user_service import register_user, authenticate_user, get_user_by_email

PASSWORD = "TwiggyTest@123"
EMAIL = "verified-test@example.com"

class TestEmailRegistration(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(patch.stopall)
        patch.object(database, "DB_PATH", Path(tmp.name)/"isolated.db").start()
        database.create_users_table()
        self.clock = 1000000
        patch.object(rv, "now", side_effect=lambda:self.clock).start()
        patch.object(rv, "load_smtp_config", return_value=object()).start()
        self.inbox = []
        self.mail = patch.object(rv,"send_verification_email",side_effect=lambda c,e,code:self.inbox.append((e,code))).start()
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def register(self,email=EMAIL,password=PASSWORD):
        return self.client.post("/auth/register",json={"full_name":"Test Customer","email":email,"password":password})

    def issue(self):
        response=self.register()
        self.assertEqual(response.status_code,202,response.text)
        self.assertEqual(response.json()["status"],"verification_required")
        self.assertNotIn("code",response.json())
        self.assertNotIn("user",response.json())
        return response.json()["challenge_id"],self.inbox[-1][1]

    def verify(self,cid,code):
        return self.client.post("/auth/register/verify",json={"challenge_id":cid,"code":code})

    def test_verified_only_then_login(self):
        cid,code=self.issue()
        self.assertIsNone(get_user_by_email(EMAIL))
        self.assertEqual(self.client.post("/auth/login",data={"username":EMAIL,"password":PASSWORD}).status_code,401)
        result=self.verify(cid,code)
        self.assertEqual(result.status_code,201,result.text)
        self.assertNotIn("password_hash",result.json()["user"])
        self.assertEqual(self.client.post("/auth/login",data={"username":EMAIL,"password":PASSWORD}).status_code,200)
        self.assertEqual(self.verify(cid,code).status_code,400)

    def test_weak_password_never_sent(self):
        for weak in ["abcdef1!","ABCDEF1!","GoodPassword!","GoodPassword1","Aa1!","Aa1 "+"x"*5]:
            with self.subTest(weak=weak):
                self.assertEqual(self.register(password=weak).status_code,422)
        self.assertEqual(self.mail.call_count,0)

    def test_pending_password_and_code_not_plaintext(self):
        cid,code=self.issue()
        conn=database.get_connection()
        try:
            row=conn.execute("SELECT * FROM pending_email_registrations WHERE challenge_id=?",(cid,)).fetchone()
            self.assertTrue(row["password_hash"].startswith("$argon2id$"))
            self.assertNotEqual(row["code_hash"],code)
            self.assertEqual(len(row["code_hash"]),64)
            self.assertEqual(row["sent"],1)
        finally:conn.close()

    def test_attempt_limit_persists(self):
        cid,code=self.issue()
        wrong="999999" if code!="999999" else "000000"
        for i in range(5):
            self.assertEqual(self.verify(cid,wrong).status_code,429 if i==4 else 400)
        self.assertEqual(self.verify(cid,code).status_code,429)
        self.assertIsNone(get_user_by_email(EMAIL))

    def test_expired_code(self):
        cid,code=self.issue()
        self.clock+=601
        self.assertEqual(self.verify(cid,code).status_code,400)
        self.assertIsNone(get_user_by_email(EMAIL))

    def test_send_failure_never_creates_account(self):
        self.mail.side_effect=rv.RegistrationError(503,"Verification email could not be sent.")
        self.assertEqual(self.register().status_code,503)
        self.assertIsNone(get_user_by_email(EMAIL))
        conn=database.get_connection()
        try:self.assertEqual(conn.execute("SELECT COUNT(*) FROM pending_email_registrations").fetchone()[0],0)
        finally:conn.close()

    def test_unconfigured_sender(self):
        with patch.object(rv,"load_smtp_config",side_effect=rv.RegistrationError(503,"Not configured")):
            self.assertEqual(self.register().status_code,503)
        self.assertEqual(self.mail.call_count,0)

    def test_resend_rate_and_invalidation(self):
        cid,code=self.issue()
        self.assertEqual(self.register().status_code,429)
        self.clock+=61
        new,new_code=self.issue()
        self.assertNotEqual(cid,new)
        self.assertEqual(self.verify(cid,code).status_code,400)
        self.assertEqual(self.verify(new,new_code).status_code,201)

    def test_existing_account_login_unchanged(self):
        user=register_user("Existing Customer",EMAIL,"oldpass123")
        self.assertEqual(self.register().status_code,409)
        self.assertEqual(self.mail.call_count,0)
        self.assertEqual(authenticate_user(EMAIL,"oldpass123")["id"],user["id"])

    def test_concurrent_verification_consumed_once(self):
        cid,code=self.issue()
        def verify():
            try:
                rv.verify_registration(cid,code)
                return 201
            except rv.RegistrationError as error:return error.status
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:verify(),range(2)))
        self.assertEqual(sorted(results),[201,400])
        conn=database.get_connection()
        try:self.assertEqual(conn.execute("SELECT COUNT(*) FROM users WHERE email=?",(EMAIL,)).fetchone()[0],1)
        finally:conn.close()

class TestSMTPTransport(unittest.TestCase):
    def test_starttls_accepted_and_rejected(self):
        config=rv.SMTPConfig("smtp.example.com",587,"starttls","sender@example.com","test-only","sender@example.com")
        with patch.object(rv.smtplib,"SMTP") as smtp:
            conn=smtp.return_value.__enter__.return_value
            conn.send_message.return_value={}
            rv.send_verification_email(config,EMAIL,"123456")
            conn.starttls.assert_called_once()
            conn.login.assert_called_once_with("sender@example.com","test-only")
            self.assertIn("123456",conn.send_message.call_args.args[0].get_content())
            conn.send_message.return_value={EMAIL:(550,b"rejected")}
            with self.assertRaises(rv.RegistrationError):rv.send_verification_email(config,EMAIL,"123456")

    def test_ssl_transport(self):
        config=rv.SMTPConfig("smtp.example.com",465,"ssl","sender@example.com","test-only","sender@example.com")
        with patch.object(rv.smtplib,"SMTP_SSL") as smtp:
            conn=smtp.return_value.__enter__.return_value
            conn.send_message.return_value={}
            rv.send_verification_email(config,EMAIL,"123456")
            self.assertIsNotNone(smtp.call_args.kwargs["context"])
            conn.login.assert_called_once()

if __name__=="__main__":
    unittest.main(verbosity=2)
