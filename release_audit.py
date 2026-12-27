"""Read-only release scan for obvious secret/data leaks. No git actions that mutate history."""
import argparse
import re
import subprocess
from pathlib import Path, PurePosixPath

ROOT=Path(__file__).resolve().parent
PATTERN=r"AIza[0-9A-Za-z_-]{35}|gh[pousr]_[0-9A-Za-z_]{30,}|github_pat_[0-9A-Za-z_]{30,}|-----BEGIN ([A-Z]+ )?PRIVATE KEY-----|sk-[0-9A-Za-z_-]{32,}"


def git(*args, allow_no_match=False):
    p=subprocess.run(["git",*args],cwd=ROOT,capture_output=True)
    if p.returncode and not (allow_no_match and p.returncode==1):
        raise RuntimeError("Git check failed: "+args[0])
    return p.stdout.decode("utf-8",errors="replace")


def forbidden(name):
    p=PurePosixPath(name)
    parts=p.parts
    base=p.name.lower()
    if base==".env.example": return False
    return (base==".env" or base.startswith(".env.") or base.endswith((".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm", ".db-journal", ".pem", ".key", ".p12", ".pfx")) or any(x in {".venv", "__pycache__", "reports"} or x.startswith(".twiggy") for x in parts) or base.endswith((".bak", ".zip")) or base.endswith("_source.txt"))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history",action="store_true",help="also inspect all local reachable commits for obvious token patterns")
    args=parser.parse_args()
    if git("rev-parse","--is-inside-work-tree").strip()!="true": raise SystemExit("Run in a Git checkout")
    tracked=set(git("ls-files","-z").split("\0"))-{''}
    archived=set(git("log","--all","--format=", "--name-only","-z").split("\0"))-{''} if args.history else set()
    bad=sorted({name.strip() for name in tracked|archived if forbidden(name.strip())})
    for name in bad: print("REVIEW PRIVATE/GENERATED PATH:",name)
    # Return paths only: never print the matching credential value.
    hits=set(git("grep","--cached","-I","-l","-E","-e",PATTERN,"--", ".",allow_no_match=True).splitlines())
    hits.update(git("grep","-I","-l","-E","-e",PATTERN,"--", ".",allow_no_match=True).splitlines())
    if args.history:
        commits=git("rev-list","--all").splitlines()
        for start in range(0,len(commits),15):
            hits.update(git("grep","-I","-l","-E","-e",PATTERN,*commits[start:start+15],"--",".",allow_no_match=True).splitlines())
    for hit in sorted(hits): print("REVIEW POSSIBLE TOKEN OR PRIVATE KEY (path only):",hit)
    git("diff","--check")
    git("diff","--cached","--check")
    if bad or hits:
        print("RELEASE AUDIT BLOCKED: inspect listed paths privately; rotate exposed credentials before publishing. Do not blindly rewrite history.")
        raise SystemExit(1)
    print("PASS: basic tracked/staged file and token-pattern checks"+(" including local reachable history" if args.history else ""))
    print("Limit: heuristic scan only; inspect all branches/remotes and deploy configuration separately. No secrets are printed.")

if __name__=="__main__": main()
