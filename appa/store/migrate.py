"""Apply migrations/NNNN_*.sql in order, each once, in its own transaction.

Runs as appa_owner (MIGRATE_DATABASE_URL) and refuses to run as a superuser: the tables must be owned
by an ordinary role so the app roles' GRANTs are the only access they have.
"""

from __future__ import annotations

import re
from pathlib import Path

from appa.store import db

DIR = Path(__file__).resolve().parents[2] / "migrations"
_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


class SuperuserRefused(RuntimeError):
    """The migration role is a superuser."""


def files(directory: Path = DIR) -> list[Path]:
    """Migration files in order. A file not named NNNN_words.sql is an error, not silently skipped."""
    out = []
    for p in sorted(directory.glob("*.sql")):
        if not _NAME.match(p.name):
            raise ValueError(f"migration file {p.name} must be named NNNN_words.sql")
        out.append(p)
    return out


def run(env: str = "MIGRATE_DATABASE_URL", directory: Path = DIR) -> list[str]:
    """Apply what's missing; returns the names applied."""
    applied = []
    with db.direct(env) as conn:
        if conn.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user").fetchone()["rolsuper"]:
            raise SuperuserRefused("migrations must run as appa_owner, not a superuser")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz "
            "NOT NULL DEFAULT now())"
        )
        conn.commit()
        done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations")}
        for path in files(directory):
            if path.name in done:
                continue
            with conn.transaction():
                conn.execute(path.read_text())
                conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
            applied.append(path.name)
    return applied
