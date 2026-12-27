"""Authenticated, password-confirmed deletion for the audited SQLite schema."""
from contextlib import contextmanager
import hmac
import sqlite3
import time

from app.database import get_connection
from app.security import verify_password

REQUIRED_TABLES = frozenset({
    "users", "customer_profiles", "customer_addresses", "carts", "cart_items",
    "orders", "order_confirmations", "order_items", "order_status_events",
    "evaluation_customers", "agent_conversations", "agent_turns", "agent_tool_events",
    "agent_action_approvals", "agent_action_dispatches", "restaurants", "dishes",
})
OPTIONAL_TABLES = frozenset({"sqlite_sequence", "pending_email_registrations",
                            "registration_send_events", "account_deletion_attempts", "browser_sessions"})
RATE_WINDOW = 900
MAX_ATTEMPTS = 5

class AccountDeletionError(Exception):
    def __init__(self,status,message):
        super().__init__(message)
        self.status=status

@contextmanager
def write_transaction():
    conn=get_connection()
    try:
        if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise AccountDeletionError(503,"Account deletion requires database integrity enforcement.")
        conn.execute("PRAGMA secure_delete=ON")
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()

def require_schema(conn):
    tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not REQUIRED_TABLES.issubset(tables) or not tables.issubset(REQUIRED_TABLES|OPTIONAL_TABLES):
        raise AccountDeletionError(503,"Account deletion is unavailable until the database schema is reviewed.")
    return tables

def reserve_password_attempt(user_id):
    timestamp=int(time.time())
    with write_transaction() as conn:
        require_schema(conn)
        user=conn.execute("SELECT password_hash,is_active FROM users WHERE id=?",(user_id,)).fetchone()
        if user is None or not user["is_active"]:
            raise AccountDeletionError(401,"Customer authentication is no longer valid.")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS account_deletion_attempts (
                user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                window_start INTEGER NOT NULL,
                attempts INTEGER NOT NULL CHECK(attempts BETWEEN 1 AND 5)
            )
        """)
        row=conn.execute("SELECT window_start,attempts FROM account_deletion_attempts WHERE user_id=?",(user_id,)).fetchone()
        if row and timestamp-row["window_start"]<RATE_WINDOW and row["attempts"]>=MAX_ATTEMPTS:
            raise AccountDeletionError(429,"Too many password attempts. Try again in 15 minutes.")
        start=row["window_start"] if row and timestamp-row["window_start"]<RATE_WINDOW else timestamp
        total=row["attempts"]+1 if row and start==row["window_start"] else 1
        conn.execute("""INSERT INTO account_deletion_attempts(user_id,window_start,attempts)
            VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET window_start=excluded.window_start, attempts=excluded.attempts""",
            (user_id,start,total))
        return user["password_hash"]

def require_idle(conn,user_id):
    if conn.execute("SELECT 1 FROM orders WHERE user_id=? AND status NOT IN ('DELIVERED','CANCELLED') LIMIT 1",(user_id,)).fetchone():
        raise AccountDeletionError(409,"An order is still active. Finish or cancel it before deleting your account.")
    if conn.execute("SELECT 1 FROM agent_turns WHERE user_id=? AND status='RUNNING' LIMIT 1",(user_id,)).fetchone():
        raise AccountDeletionError(409,"An AI conversation turn is still running. Reconnect and finish it first.")
    if conn.execute("SELECT 1 FROM agent_action_approvals WHERE user_id=? AND state IN ('CLAIMED','UNKNOWN') LIMIT 1",(user_id,)).fetchone():
        raise AccountDeletionError(409,"An AI action has an unresolved outcome. Resolve it before deleting your account.")
    if conn.execute("""SELECT 1 FROM agent_tool_events WHERE user_id=?
        GROUP BY turn_id,tool_name
        HAVING SUM(CASE WHEN event_type='STARTED' THEN 1 ELSE 0 END)>
               SUM(CASE WHEN event_type IN ('SUCCEEDED','FAILED') THEN 1 ELSE 0 END)
        LIMIT 1""",(user_id,)).fetchone():
        raise AccountDeletionError(409,"A tool operation has an unresolved outcome. Resolve it before deleting your account.")

# Fixed SQL for the supplied schema. Never take table names or IDs from the client.
DELETE_QUERIES = (
    "DELETE FROM agent_action_dispatches WHERE approval_id IN (SELECT id FROM agent_action_approvals WHERE user_id=?)",
    "DELETE FROM agent_action_approvals WHERE user_id=?",
    "DELETE FROM agent_tool_events WHERE user_id=?",
    "DELETE FROM agent_turns WHERE user_id=?",
    "DELETE FROM agent_conversations WHERE user_id=?",
    "DELETE FROM order_status_events WHERE order_id IN (SELECT id FROM orders WHERE user_id=?)",
    "DELETE FROM order_items WHERE order_id IN (SELECT id FROM orders WHERE user_id=?)",
    "DELETE FROM orders WHERE user_id=?",
    "DELETE FROM order_confirmations WHERE user_id=?",
    "DELETE FROM cart_items WHERE user_id=?",
    "DELETE FROM carts WHERE user_id=?",
    "DELETE FROM customer_addresses WHERE user_id=?",
    "DELETE FROM customer_profiles WHERE user_id=?",
    "DELETE FROM evaluation_customers WHERE user_id=?",
    "DELETE FROM account_deletion_attempts WHERE user_id=?",
)

def delete_customer_account(user_id,password,confirmation):
    if confirmation != "DELETE":
        raise AccountDeletionError(422,"Type DELETE to confirm permanent account deletion.")
    if not isinstance(password,str) or not 1<=len(password)<=128:
        raise AccountDeletionError(422,"Enter your current password.")
    previous_hash=reserve_password_attempt(user_id)
    if not verify_password(password,previous_hash):
        raise AccountDeletionError(403,"Current password is incorrect.")
    with write_transaction() as conn:
        tables=require_schema(conn)
        user=conn.execute("SELECT email,password_hash,is_active FROM users WHERE id=?",(user_id,)).fetchone()
        if user is None or not user["is_active"]:
            raise AccountDeletionError(401,"Customer authentication is no longer valid.")
        if not hmac.compare_digest(user["password_hash"],previous_hash):
            raise AccountDeletionError(409,"Account credentials changed. Please sign in again.")
        require_idle(conn,user_id)
        for query in DELETE_QUERIES:
            conn.execute(query,(user_id,))
        if "pending_email_registrations" in tables:
            conn.execute("DELETE FROM pending_email_registrations WHERE email=?",(user["email"],))
        if conn.execute("DELETE FROM users WHERE id=?",(user_id,)).rowcount!=1:
            raise AccountDeletionError(409,"Account deletion could not be confirmed.")
        if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise AccountDeletionError(503,"Account deletion rolled back because database integrity could not be verified.")
    return {"status":"deleted","message":"Account deleted successfully."}
