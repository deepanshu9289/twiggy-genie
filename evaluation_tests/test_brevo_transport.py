"""Mocked email transport checks; no real credentials/email/database required."""
import os
import unittest
from unittest.mock import patch
import httpx
from app import brevo_transport as bt

class TestBrevoTransport(unittest.TestCase):
    def test_config(self):
        with patch.dict(os.environ,{"TWIGGY_BREVO_API_KEY":"fixture-key","TWIGGY_BREVO_FROM":"sender@example.com"},clear=True):
            cfg=bt.load_brevo_config(lambda s:s)
            self.assertNotIn("fixture-key",repr(cfg))
            self.assertEqual(cfg.sender,"sender@example.com")
    def test_missing_key(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(bt.EmailDeliveryError): bt.load_brevo_config(lambda s:s)
    def test_invalid_key(self):
        with patch.dict(os.environ,{"TWIGGY_BREVO_API_KEY":"invalid\nkey","TWIGGY_BREVO_FROM":"sender@example.com"},clear=True):
            with self.assertRaises(bt.EmailDeliveryError): bt.load_brevo_config(lambda s:s)
    def test_success(self):
        with patch.object(bt.httpx,"Client") as factory:
            client=factory.return_value.__enter__.return_value
            client.post.return_value=httpx.Response(201,json={"messageId":"example-id"})
            bt.send_brevo_verification(bt.BrevoConfig("fixture-key","sender@example.com"),"recipient@example.com","123456")
            args=client.post.call_args
            self.assertEqual(args.args[0],"https://api.brevo.com/v3/smtp/email")
            self.assertEqual(args.kwargs["json"]["to"],[{"email":"recipient@example.com"}])
            self.assertIn("123456",args.kwargs["json"]["textContent"])
            self.assertFalse(factory.call_args.kwargs["follow_redirects"])
            self.assertFalse(factory.call_args.kwargs["trust_env"])
    def test_rejections(self):
        for response in (httpx.Response(401,text="private-key 123456"), httpx.Response(429), httpx.Response(302),httpx.Response(201,json={}),httpx.Response(201,text="bad json")):
            with self.subTest(status=response.status_code),patch.object(bt.httpx,"Client") as factory:
                factory.return_value.__enter__.return_value.post.return_value=response
                with self.assertRaises(bt.EmailDeliveryError) as ctx: bt.send_brevo_verification(bt.BrevoConfig("fixture-key","sender@example.com"),"recipient@example.com","123456")
                self.assertNotIn("123456",str(ctx.exception))
                self.assertNotIn("fixture-key",str(ctx.exception))
    def test_timeout(self):
        with patch.object(bt.httpx,"Client") as factory:
            factory.return_value.__enter__.return_value.post.side_effect=httpx.ReadTimeout("private-key 123456")
            with self.assertRaises(bt.EmailDeliveryError) as ctx: bt.send_brevo_verification(bt.BrevoConfig("fixture-key","sender@example.com"),"recipient@example.com","123456")
            self.assertNotIn("123456",str(ctx.exception))
    def test_invalid_code_does_not_send(self):
        with patch.object(bt.httpx,"Client") as factory:
            with self.assertRaises(bt.EmailDeliveryError): bt.send_brevo_verification(bt.BrevoConfig("fixture-key","sender@example.com"),"recipient@example.com","not-an-otp")
            factory.assert_not_called()
