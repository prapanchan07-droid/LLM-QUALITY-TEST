"""Check the local setup. It prints variable names and counts, never values.

    python scripts/doctor.py [--mock-url http://127.0.0.1:8001]

Exit code 1 if a required check fails.
"""

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402

from app import db  # noqa: E402
from app.config import ENV_FILE, get_secret  # noqa: E402

REQUIRED = ("DATABASE_URL", "MOCK_APP_TEST_KEY")
OPTIONAL = ("QE_ADMIN_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "QE_API_KEY",
            "RAG_APP_TEST_KEY", "MULTI_APP_TEST_KEY")
MOCK_RULE = ("MOCK_APP_TEST_KEY is empty: a worktree's .env needs its own random value "
             "(git-ignored, never printed)")

ADMIN_RULE = "QE_ADMIN_KEY is empty: the API accepts requests from this machine only"

Check = tuple[str, str]  # (OK | WARN | FAIL, message)


def check_variables(lookup=get_secret) -> list[Check]:
    checks = []
    for name in REQUIRED + OPTIONAL:
        if lookup(name):
            checks.append(("OK", f"{name} is set"))
        elif name == "QE_ADMIN_KEY":
            checks.append(("WARN", ADMIN_RULE))
        elif name == "MOCK_APP_TEST_KEY":
            checks.append(("FAIL", MOCK_RULE))
        else:
            checks.append(("FAIL" if name in REQUIRED else "WARN", f"{name} is empty"))
    return checks


def check_mock(url: str, get=httpx.get) -> Check:
    try:
        status = get(f"{url.rstrip('/')}/health", timeout=5).status_code
    except httpx.HTTPError as exc:
        return "FAIL", f"mock app does not answer: {type(exc).__name__}"
    if status != 200:
        return "FAIL", f"mock app answered HTTP {status}"
    return "OK", "mock app answers"


def _held(pool, wait_s: float = 15.0) -> int:
    """Connections still out. The pool counts one it is opening before it is
    available, so give it time before calling that a leak."""
    deadline = time.monotonic() + wait_s
    while True:
        stats = pool.get_stats()
        held = stats["pool_size"] - stats["pool_available"]
        if not held or time.monotonic() >= deadline:
            return held
        time.sleep(0.2)


def check_database() -> list[Check]:
    """Answers a query, then use every connection at once and see them all return."""
    def query(_) -> None:
        with db.connection() as conn:
            conn.execute("select 1")

    try:
        pool = db.open_pool()
        if pool is None:
            return [("FAIL", "database not checked: DATABASE_URL is empty, or cannot be read (see above)")]
        query(0)
        checks = [("OK", "database answers")]
        with ThreadPoolExecutor(pool.max_size) as threads:
            list(threads.map(query, range(pool.max_size * 2)))
        held = _held(pool)
        db.close_pool()
        if held or not pool.closed:
            checks.append(("FAIL", f"pool leaked {held} connection(s)"))
        else:
            checks.append(("OK", "pool opens and closes without leaks"))
        return checks
    except Exception as exc:  # the message could hold the URL
        db.close_pool()
        return [("FAIL", f"database check failed: {type(exc).__name__}")]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mock-url", default="http://127.0.0.1:8001")
    args = parser.parse_args(argv)

    checks = [("OK" if ENV_FILE.exists() else "WARN",
               ".env found" if ENV_FILE.exists() else ".env not found at the repo root")]
    checks += check_variables()
    checks += check_database()
    checks.append(check_mock(args.mock_url))
    for level, message in checks:
        print(f"{level:4} {message}")
    return 1 if any(level == "FAIL" for level, _ in checks) else 0


if __name__ == "__main__":
    sys.exit(main())
