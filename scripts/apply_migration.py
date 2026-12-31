"""Apply backend/migrations/*.sql in filename order using DATABASE_URL.

Applied files are recorded in schema_migrations, so re-running is safe.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import psycopg  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import url_problem  # noqa: E402

MIGRATIONS_DIR = ROOT / "backend" / "migrations"


def apply_migrations(conn, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending files, one transaction each. `conn` must be autocommit."""
    conn.execute(
        "create table if not exists schema_migrations ("
        "filename text primary key, applied_at timestamptz not null default now())"
    )
    conn.execute("alter table schema_migrations enable row level security")
    done = {r[0] for r in conn.execute("select filename from schema_migrations")}

    applied = []
    for path in sorted(directory.glob("*.sql")):
        if path.name in done:
            continue
        with conn.transaction():
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute(
                "insert into schema_migrations (filename) values (%s)", (path.name,)
            )
        applied.append(path.name)
    return applied


def main() -> int:
    url = get_settings().database_url
    if not url or not url.get_secret_value():
        print("DATABASE_URL is not set. Add it to .env.", file=sys.stderr)
        return 1
    if problem := url_problem(url.get_secret_value()):
        print(problem, file=sys.stderr)
        return 1
    with psycopg.connect(
        url.get_secret_value(), autocommit=True, prepare_threshold=None
    ) as conn:
        applied = apply_migrations(conn)
    print("Applied: " + (", ".join(applied) if applied else "nothing (up to date)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
