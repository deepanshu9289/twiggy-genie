"""HTTPS transactional registration delivery; never log OTPs or credentials."""
import os
import re
from dataclasses import dataclass
import httpx


class EmailDeliveryError(Exception):
    pass


@dataclass(frozen=True, repr=False)
class BrevoConfig:
    api_key: str
    sender: str


def load_brevo_config(normalize_email):
    try:
        key = os.getenv("TWIGGY_BREVO_API_KEY", "").strip()
        sender = normalize_email(os.getenv("TWIGGY_BREVO_FROM", ""))
        if not key or len(key) > 1024 or any(c.isspace() or ord(c) < 33 or ord(c) > 126 for c in key):
            raise ValueError()
        return BrevoConfig(key, sender)
    except (ValueError, TypeError):
        raise EmailDeliveryError("Registration email service is not configured.") from None


def send_brevo_verification(config, email, code):
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
        raise EmailDeliveryError("Verification email could not be sent. Please try again later.")
    payload = {
        "sender": {"name": "Twiggy Genie", "email": config.sender},
        "to": [{"email": email}],
        "subject": "Verify your Twiggy Genie account",
        "textContent": "Your Twiggy Genie registration code is: " + code
                       + "\n\nIt expires in 10 minutes. Never share this code."
                       + "\nIf you did not request registration, ignore this email."
    }
    try:
        with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
            response = client.post("https://api.brevo.com/v3/smtp/email", headers={
                "api-key": config.api_key, "accept": "application/json"
            }, json=payload)
        if response.status_code != 201:
            raise ValueError()
        body = response.json()
        if not isinstance(body, dict) or not isinstance(body.get("messageId"), str) or not body["messageId"].strip():
            raise ValueError()
    except (httpx.HTTPError, ValueError, UnicodeError):
        # No provider response bodies, payloads, API key, or OTP in exceptions.
        raise EmailDeliveryError("Verification email could not be sent. Please try again later.") from None
