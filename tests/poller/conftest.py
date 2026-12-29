"""Poller tests: fake feeds, a fake clock, a mock HTTP transport (no network, no DNS) and the `pg` test schema."""

from __future__ import annotations

import httpx
import pytest
from pollhelp import Clock, FakeBoard, FakeList

from appa import feeds
from appa.poller import publish
from appa.poller.config import Settings
from appa.sources import http


@pytest.fixture
def web(monkeypatch):
    """No network: check_url accepts everything without DNS, and requests go to `web.routes` (url prefix ->
    status or httpx.Response); anything unrouted is a 404. `web.calls` lists the URLs asked for."""

    class Web:
        routes: dict = {}
        calls: list = []

    w = Web()
    w.routes, w.calls = {}, []

    def handler(req: httpx.Request) -> httpx.Response:
        """Answer from the routes table."""
        url = str(req.url)
        w.calls.append(url)
        for prefix, v in sorted(w.routes.items(), key=lambda kv: -len(kv[0])):
            if url.startswith(prefix):
                return v if isinstance(v, httpx.Response) else httpx.Response(v, json={})
        return httpx.Response(404)

    monkeypatch.setattr(http, "check_url", lambda url: None)
    monkeypatch.setattr(http, "_transport", httpx.MockTransport(handler))
    return w


@pytest.fixture
def board(monkeypatch):
    """A fake employer ATS, registered as 'fakeats' (public_use allowed)."""
    feeds.load_all()
    b = FakeBoard()
    monkeypatch.setitem(feeds.BOARDS, b.feed.ats, b.feed)
    publish.ats_domains.cache_clear()
    yield b
    publish.ats_domains.cache_clear()


@pytest.fixture
def lst(monkeypatch):
    """A fake list feed, registered as 'fakelist' (public_use allowed)."""
    feeds.load_all()
    f = FakeList()
    monkeypatch.setitem(feeds.LISTS, f.feed.name, f.feed)
    return f


@pytest.fixture
def clock():
    """The fake clock."""
    return Clock()


@pytest.fixture
def poller(pg, web, clock, monkeypatch):
    """A Poller on the test schema with tiny host gaps, no retry pauses and the fake clock."""
    from appa.poller.run import Poller

    monkeypatch.delenv("POLLER_DATABASE_URL", raising=False)
    settings = Settings(workers=2, retry_pauses=(), default_gap=0.001, host_gaps=(), idle_sleep=0)
    p = Poller(pg.poller, settings, clock=clock, sleep=lambda s: None)
    yield p
    p.close()
