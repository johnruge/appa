"""Database connections. Each program connects as its own limited role, from an environment variable:

    DATABASE_URL          the role this program runs as (appa_poller or appa_web)
    MIGRATE_DATABASE_URL  appa_owner, used only by `appa migrate`

Credentials only ever come from the environment. Every query uses bound parameters.
"""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_pool: ConnectionPool | None = None
_lock = threading.Lock()  # two first requests at once must not open two pools


class NoDatabase(RuntimeError):
    """DATABASE_URL isn't set."""


def url(env: str = "DATABASE_URL") -> str:
    """The connection string from the environment, or an error saying which variable is missing."""
    value = os.environ.get(env, "").strip()
    if not value:
        raise NoDatabase(f"{env} is not set (see .env.example)")
    return value


def pool(min_size: int = 1, max_size: int = 10) -> ConnectionPool:
    """The process's shared pool, opened on first use. Connections wait at most 10s for a free slot."""
    global _pool
    with _lock:
        if _pool is None:
            _pool = ConnectionPool(
                url(),
                min_size=min_size,
                max_size=max_size,
                timeout=10,
                kwargs={"row_factory": dict_row, "connect_timeout": 5, "application_name": "appa"},
                open=True,
            )
        return _pool


@contextmanager
def connect():
    """A pooled connection in a transaction (committed on success, rolled back on error)."""
    with pool().connection() as conn:
        yield conn


def direct(env: str = "DATABASE_URL") -> psycopg.Connection:
    """A single unpooled connection (migrations, scripts, tests)."""
    return psycopg.connect(url(env), row_factory=dict_row, connect_timeout=5, application_name="appa")


def close() -> None:
    """Close the pool (on shutdown)."""
    global _pool
    with _lock:
        old, _pool = _pool, None
    if old is not None:
        old.close()
