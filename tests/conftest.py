"""Shared test setup. Tests never touch the network or real keys."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_real_api_keys(monkeypatch):
    """Tests never use your real keys from .env: no live API sources, no Google access.
    (load_env only fills unset variables, so an empty value here wins.)"""
    for var in (
        "ADZUNA_APP_KEY",
        "ADZUNA_APP_ID",
        "RAPIDAPI_KEY",
        "FINDWORK_API_KEY",
        "USAJOBS_API_KEY",
        "THEMUSE_API_KEY",
    ):
        monkeypatch.setenv(var, "")


# ---- the test database -------------------------------------------------------------------------------
# Tests that need Postgres use the `pg` fixture. Each test session builds the tables in its own schema
# of the local test database (scripts/dev-db.sh), so parallel runs don't collide, and drops it after.
# Without a test database those tests are skipped.

import os  # noqa: E402
import secrets  # noqa: E402
from urllib.parse import quote  # noqa: E402

TABLES = (
    "passed_over",
    "job_pages",
    "job_evidence",
    "job_match",
    "job_text",
    "job_sightings",
    "poll_runs",
    "jobs",
    "sources",
    "title_words",
    "fetch_limits",
)


class PG:
    """Connection strings for each role, all pointed at this session's schema."""

    def __init__(self, schema: str):
        self.schema = schema
        opt = quote(f"-csearch_path={schema},public", safe="")
        self.owner = f"{os.environ['TEST_MIGRATE_DATABASE_URL']}&options={opt}"
        self.poller = f"{os.environ['TEST_POLLER_DATABASE_URL']}&options={opt}"
        self.web = f"{os.environ['TEST_WEB_DATABASE_URL']}&options={opt}"

    def connect(self, role: str = "poller"):
        """A direct connection as one role ('owner', 'poller' or 'web')."""
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(getattr(self, role), row_factory=dict_row, autocommit=False)

    def use(self, monkeypatch, role: str = "poller") -> None:
        """Point the app's DATABASE_URL at this schema as `role`, with a fresh pool."""
        from appa.store import db

        db.close()
        monkeypatch.setenv("DATABASE_URL", getattr(self, role))

    def clean(self) -> None:
        """Empty every table (as the owner)."""
        with self.connect("owner") as c:
            from psycopg import sql

            names = sql.SQL(", ").join(sql.Identifier(t) for t in TABLES)
            c.execute(sql.SQL("TRUNCATE {} RESTART IDENTITY CASCADE").format(names))


@pytest.fixture(scope="session")
def _pg_session():
    from appa.env import load_dev

    load_dev()
    if not os.environ.get("TEST_MIGRATE_DATABASE_URL"):
        pytest.skip("no test database (run scripts/dev-db.sh)")
    pg = PG(f"t_{secrets.token_hex(4)}")
    import psycopg
    from psycopg import sql

    schema = sql.Identifier(pg.schema)
    with psycopg.connect(os.environ["TEST_MIGRATE_DATABASE_URL"], autocommit=True) as c:
        c.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        c.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO appa_poller, appa_web").format(schema))
    from appa.store import migrate

    os.environ["_APPA_TEST_OWNER"] = pg.owner
    migrate.run("_APPA_TEST_OWNER")
    yield pg
    from appa.store import db

    db.close()
    with psycopg.connect(os.environ["TEST_MIGRATE_DATABASE_URL"], autocommit=True) as c:
        c.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


@pytest.fixture
def pg(_pg_session, monkeypatch):
    """The test database, emptied before each test; DATABASE_URL points at it as appa_poller."""
    _pg_session.clean()
    _pg_session.use(monkeypatch, "poller")
    yield _pg_session
    from appa.store import db

    db.close()
