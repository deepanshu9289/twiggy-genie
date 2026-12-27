"""Start an isolated, persistent, single-worker deployment; no customer DB is copied."""
import os
from pathlib import Path

def main():
    # Provider supplies these as environment variables (not a committed .env).
    from app.ai_config import load_ai_config
    from app.database import DB_PATH, get_connection
    from app.mcp_security import MCP_PUBLIC_BASE_URL
    if not MCP_PUBLIC_BASE_URL.startswith("https://"):
        raise RuntimeError("Set TWIGGY_PUBLIC_BASE_URL to the actual public HTTPS origin.")
    if not os.getenv("TWIGGY_DB_PATH"):
        raise RuntimeError("Set TWIGGY_DB_PATH to a writable persistent volume.")
    load_ai_config(require_api_key=True)
    DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    from seed_database import seed_database
    seed_database()
    conn=get_connection()
    try:
        if (conn.execute("PRAGMA integrity_check").fetchone()[0]!="ok"
            or conn.execute("PRAGMA foreign_key_check").fetchone()
            or conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]!=120
            or conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0]!=3000):
            raise RuntimeError("Persistent database validation failed.")
    finally:
        conn.close()
    import uvicorn
    uvicorn.run("app.api:app",host="0.0.0.0",port=int(os.getenv("PORT","8000")),workers=1)

if __name__=="__main__":
    main()
