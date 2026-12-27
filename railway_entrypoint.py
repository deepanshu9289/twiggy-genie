"""Railway volume initialization; run the application as unprivileged UID 10001."""
import os
import sys
import stat
from pathlib import Path

ROOT = Path("/app/storage")
UID = 10001
GID = 10001


def main():
    if os.getenv("RAILWAY_PROJECT_ID"):
        # Require the expected persistent storage; never silently use ephemeral data.
        if os.getenv("RAILWAY_VOLUME_MOUNT_PATH") != str(ROOT):
            raise RuntimeError("Attach a Railway volume at /app/storage before startup.")
        if os.getenv("TWIGGY_DB_PATH") != str(ROOT / "twiggy.db"):
            raise RuntimeError("Set TWIGGY_DB_PATH=/app/storage/twiggy.db.")
        if ROOT.is_symlink() or not ROOT.is_dir():
            raise RuntimeError("Invalid Railway storage directory.")
        # Verify a mount is present using the Linux mount table (including bind mounts).
        mounts = Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines()
        if not any(len(line.split()) > 5 and line.split()[4] == str(ROOT) for line in mounts):
            raise RuntimeError("Railway volume is not mounted; refusing ephemeral database.")
        if os.getuid() == 0:
            # Only the known volume directory and SQLite files, not arbitrary contents.
            os.chown(ROOT, UID, GID)
            os.chmod(ROOT, 0o700)
            for name in ("twiggy.db", "twiggy.db-wal", "twiggy.db-shm", "twiggy.db-journal"):
                path = ROOT / name
                if path.is_symlink():
                    raise RuntimeError("Unexpected SQLite symlink.")
                if path.exists():
                    if not stat.S_ISREG(path.stat().st_mode):
                        raise RuntimeError("Unexpected SQLite file type.")
                    os.chown(path, UID, GID)
                    os.chmod(path, 0o600)
            os.setgroups([])
            os.setgid(GID)
            os.setuid(UID)
        if os.getuid() != UID or not os.access(ROOT, os.W_OK):
            raise RuntimeError("Volume permissions are incorrect. Set RAILWAY_RUN_UID=0 for the initialization entrypoint.")
    if os.getuid() == 0:
        raise RuntimeError("Refusing to run the application as root.")
    os.umask(0o077)
    os.execv(sys.executable, [sys.executable, "/app/deployment_start.py"])


if __name__ == "__main__":
    main()
