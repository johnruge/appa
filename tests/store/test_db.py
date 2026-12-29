"""The shared connection pool: one per process, even when the first requests arrive together."""

import threading
import time

from appa.store import db


class _SlowPool:
    """Stands in for ConnectionPool: slow to build, counts how many were built."""

    made = 0

    def __init__(self, *args, **kwargs):
        """Take a while, as opening a real pool does, and count this one."""
        time.sleep(0.05)
        type(self).made += 1

    def close(self):
        """Nothing to close."""


def test_first_requests_at_once_open_one_pool(monkeypatch):
    """Several threads asking for the pool at the same moment get the same one."""
    db.close()
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@/none")
    monkeypatch.setattr(db, "ConnectionPool", _SlowPool)
    _SlowPool.made = 0
    got = []
    threads = [threading.Thread(target=lambda: got.append(db.pool())) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert _SlowPool.made == 1
    assert len({id(p) for p in got}) == 1
    db.close()
