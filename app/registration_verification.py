"""Public self-registration: verified email before insertion into users."""
import hashlib
import hmac
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import time
from contextlib import contextmanager
from dataclasses import dataclass
from email.message import EmailMessage
from uuid import uuid4

from app.brevo_transport import BrevoConfig, EmailDeliveryError, load_brevo_config, send_brevo_verification
from app.database import get_connection
from app.security import JWT_SECRET_KEY, hash_password
from app.user_service import normalize_email, get_user_by_email

OTP_TTL = 600
MAX_ATTEMPTS = 5
SEND_COOLDOWN = 60

class RegistrationError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status

def validate_public_password(password):
    if (not isinstance(password, str) or not 8 <= len(password) <= 128
        or not re.search(r"[A-Z]", password)
        or not re.search(r"[a-z]", password)
        or not re.search(r"[0-9]", password)
        or not re.search(r"[\x21-\x2f\x3a-\x40\x5b-\x60\x7b-\x7e]", password)):
        raise RegistrationError(422, "Password must have 8–128 characters, uppercase and lowercase letters, a number and a special character.")

@dataclass(frozen=True, repr=False)
class SMTPConfig:
    host: str
    port: int
    mode: str
    username: str
    password: str
    sender: str

def load_smtp_config():
    # Preserve the original SMTP default and existing regression test contract.
    provider = os.getenv("TWIGGY_EMAIL_PROVIDER", "smtp").strip().lower()
    if provider == "brevo":
        try:
            return load_brevo_config(normalize_email)
        except EmailDeliveryError:
            raise RegistrationError(503, "Registration email service is not configured.") from None
    if provider != "smtp":
        raise RegistrationError(503, "Registration email service is not configured.")
    host = os.getenv("TWIGGY_SMTP_HOST", "").strip()
    username = os.getenv("TWIGGY_SMTP_USERNAME", "").strip()
    password = os.getenv("TWIGGY_SMTP_PASSWORD", "")
    mode = os.getenv("TWIGGY_SMTP_MODE", "starttls").strip().lower()
    try:
        port = int(os.getenv("TWIGGY_SMTP_PORT", "465" if mode == "ssl" else "587"))
        sender = normalize_email(os.getenv("TWIGGY_SMTP_FROM", username))
        if not host or not username or not password or not 1 <= port <= 65535 or mode not in ("starttls", "ssl"):
            raise ValueError()
        if any(c in host + username for c in "\r\n\x00"):
            raise ValueError()
    except ValueError:
        raise RegistrationError(503, "Registration email service is not configured.") from None
    return SMTPConfig(host, port, mode, username, password, sender)

def send_verification_email(config, email, code):
    if isinstance(config, BrevoConfig):
        try:
            send_brevo_verification(config, email, code)
            return
        except EmailDeliveryError:
            raise RegistrationError(503, "Verification email could not be sent. Please try again later.") from None
    msg = EmailMessage()
    msg["From"] = config.sender
    msg["To"] = email
    msg["Subject"] = "Verify your Twiggy Genie account"
    msg.set_content(
        "Your Twiggy Genie registration code is: " + code
        + "\n\nIt expires in 10 minutes. Never share this code."
        + "\nIf you did not request registration, ignore this email."
    )
    context = ssl.create_default_context()
    try:
        if config.mode == "ssl":
            with smtplib.SMTP_SSL(config.host, config.port, timeout=20, context=context) as smtp:
                smtp.login(config.username, config.password)
                refused = smtp.send_message(msg)
        else:
            with smtplib.SMTP(config.host, config.port, timeout=20) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                smtp.login(config.username, config.password)
                refused = smtp.send_message(msg)
        if refused:
            raise smtplib.SMTPException("Recipient rejected")
    except (smtplib.SMTPException, OSError, UnicodeError, ValueError):
        raise RegistrationError(503, "Verification email could not be sent. Please try again later.") from None

def digest(domain, value):
    return hmac.new(JWT_SECRET_KEY.encode("utf-8"), (domain + "\0" + value).encode("utf-8"), hashlib.sha256).hexdigest()

def otp_digest(challenge, code):
    return digest("twiggy-registration-otp-v1", challenge + ":" + code)

def now():
    return int(time.time())

@contextmanager
def write_transaction():
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pending_email_registrations (
                challenge_id TEXT PRIMARY KEY,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                full_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts BETWEEN 0 AND 5),
                sent INTEGER NOT NULL DEFAULT 0 CHECK(sent IN (0,1))
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS registration_send_events (
                rate_key TEXT NOT NULL,
                requested_at INTEGER NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_registration_send_key ON registration_send_events(rate_key, requested_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_registration_expiry ON pending_email_registrations(expires_at)")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()

def reserve_send(email, source, timestamp):
    email_key = digest("registration-rate-email", email)
    source_key = digest("registration-rate-source", str(source)[:256])
    with write_transaction() as conn:
        conn.execute("DELETE FROM registration_send_events WHERE requested_at <= ?", (timestamp-3600,))
        conn.execute("DELETE FROM pending_email_registrations WHERE expires_at <= ?", (timestamp,))
        if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            raise RegistrationError(409, "Email already registered. Please sign in.")
        for key, limit, cooldown in ((email_key, 5, SEND_COOLDOWN), (source_key, 20, 0)):
            row = conn.execute("SELECT COUNT(*),MAX(requested_at) FROM registration_send_events WHERE rate_key=?", (key,)).fetchone()
            if row[0] >= limit or (cooldown and row[1] is not None and timestamp-row[1] < cooldown):
                raise RegistrationError(429, "Too many verification requests. Please wait before requesting another code.")
        conn.executemany("INSERT INTO registration_send_events(rate_key,requested_at) VALUES (?,?)",
                         [(email_key,timestamp),(source_key,timestamp)])

def begin_registration(full_name, email, password, source):
    name = full_name.strip()
    if not 2 <= len(name) <= 100 or not name.isprintable():
        raise RegistrationError(422, "Name must contain 2 to 100 printable characters.")
    try:
        email = normalize_email(email)
    except ValueError:
        raise RegistrationError(422, "Invalid email address.") from None
    validate_public_password(password)
    if get_user_by_email(email):
        raise RegistrationError(409, "Email already registered. Please sign in.")
    config = load_smtp_config()
    timestamp = now()
    reserve_send(email, source, timestamp)
    challenge = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1000000):06d}"
    hashed_password = hash_password(password)
    expires = now()+OTP_TTL
    with write_transaction() as conn:
        if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            raise RegistrationError(409, "Email already registered. Please sign in.")
        latest = conn.execute("SELECT MAX(requested_at) FROM registration_send_events WHERE rate_key=?",
                              (digest("registration-rate-email", email),)).fetchone()[0]
        if latest != timestamp:
            raise RegistrationError(429, "A newer registration request exists. Please wait.")
        conn.execute("DELETE FROM pending_email_registrations WHERE email=?", (email,))
        conn.execute("""
            INSERT INTO pending_email_registrations
            (challenge_id,email,full_name,password_hash,code_hash,expires_at)
            VALUES (?,?,?,?,?,?)
        """, (challenge,email,name,hashed_password,otp_digest(challenge,code),expires))
    try:
        send_verification_email(config,email,code)
    except RegistrationError:
        with write_transaction() as conn:
            conn.execute("DELETE FROM pending_email_registrations WHERE challenge_id=?", (challenge,))
        raise
    with write_transaction() as conn:
        changed = conn.execute("UPDATE pending_email_registrations SET sent=1 WHERE challenge_id=? AND expires_at>?", (challenge,now())).rowcount
        if changed != 1:
            raise RegistrationError(503, "Verification request expired. Please request a new code.")
    return {"status":"verification_required","challenge_id":challenge,
            "expires_in":max(0,expires-now()),"message":"Verification email sent."}

def verify_registration(challenge, code):
    if not isinstance(challenge,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",challenge) or not isinstance(code,str) or not re.fullmatch(r"[0-9]{6}",code):
        raise RegistrationError(400, "Invalid or expired verification code.")
    problem = None
    result = None
    with write_transaction() as conn:
        row = conn.execute("SELECT * FROM pending_email_registrations WHERE challenge_id=?", (challenge,)).fetchone()
        if row is None or not row["sent"] or row["expires_at"] <= now():
            if row is not None and row["expires_at"] <= now():
                conn.execute("DELETE FROM pending_email_registrations WHERE challenge_id=?", (challenge,))
            problem = RegistrationError(400, "Invalid or expired verification code.")
        elif row["attempts"] >= MAX_ATTEMPTS:
            problem = RegistrationError(429, "Too many incorrect codes. Start registration again.")
        elif not hmac.compare_digest(row["code_hash"], otp_digest(challenge,code)):
            attempts = row["attempts"]+1
            conn.execute("UPDATE pending_email_registrations SET attempts=? WHERE challenge_id=?", (attempts,challenge))
            problem = RegistrationError(429 if attempts>=MAX_ATTEMPTS else 400, "Too many incorrect codes. Start registration again." if attempts>=MAX_ATTEMPTS else "Invalid or expired verification code.")
        else:
            if conn.execute("SELECT 1 FROM users WHERE email=?", (row["email"],)).fetchone():
                problem = RegistrationError(409, "Email already registered. Please sign in.")
            else:
                user_id = str(uuid4())
                conn.execute("INSERT INTO users(id,full_name,email,password_hash) VALUES(?,?,?,?)",
                             (user_id,row["full_name"],row["email"],row["password_hash"]))
                user = dict(conn.execute("SELECT id,full_name,email,is_active,created_at,updated_at FROM users WHERE id=?", (user_id,)).fetchone())
                user["is_active"] = bool(user["is_active"])
                result = {"message":"Email verified. Account created successfully.","user":user}
            conn.execute("DELETE FROM pending_email_registrations WHERE challenge_id=?", (challenge,))
    if problem:
        raise problem
    return result
