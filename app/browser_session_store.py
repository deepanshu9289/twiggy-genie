"""Revocable, fixed-expiry browser sessions. Only hashes of cookie secrets are stored."""
import hashlib
import re
import secrets
import time

from app.transaction_manager import database_transaction

COOKIE_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
ID_PATTERN = re.compile(r"[a-f0-9]{64}\Z")


def cookie_id(value):
    if not isinstance(value, str) or not COOKIE_PATTERN.fullmatch(value):
        return None
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def table_exists(conn):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='browser_sessions'").fetchone() is not None


def start_browser_session(user_id, minutes, previous_cookie=None):
    secret = secrets.token_urlsafe(32)
    sid = cookie_id(secret)
    expires = int(time.time()) + minutes * 60
    with database_transaction(write=True) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS browser_sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at INTEGER NOT NULL
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_browser_session_expiry ON browser_sessions(expires_at)")
        conn.execute("DELETE FROM browser_sessions WHERE expires_at<=?", (int(time.time()),))
        old = cookie_id(previous_cookie)
        if old:
            conn.execute("DELETE FROM browser_sessions WHERE session_id=?", (old,))
        # Keep the most recent 19 existing sessions plus this new session.
        conn.execute("""DELETE FROM browser_sessions WHERE user_id=? AND session_id NOT IN
            (SELECT session_id FROM browser_sessions WHERE user_id=? ORDER BY expires_at DESC,session_id LIMIT 19)""", (user_id,user_id))
        conn.execute("INSERT INTO browser_sessions VALUES (?,?,?)", (sid,user_id,expires))
    return secret,sid,expires


def active_session(sid, user_id=None):
    if not isinstance(sid,str) or not ID_PATTERN.fullmatch(sid):
        return None
    with database_transaction() as conn:
        if not table_exists(conn):
            return None
        row = conn.execute("""SELECT s.user_id,s.expires_at FROM browser_sessions s
            JOIN users u ON u.id=s.user_id WHERE s.session_id=? AND s.expires_at>? AND u.is_active=1""",
            (sid,int(time.time()))).fetchone()
        if row is None or (user_id is not None and row['user_id']!=user_id):
            return None
        return dict(row)


def revoke_browser_session(secret):
    sid = cookie_id(secret)
    if sid:
        with database_transaction(write=True) as conn:
            if table_exists(conn):
                conn.execute("DELETE FROM browser_sessions WHERE session_id=?", (sid,))
