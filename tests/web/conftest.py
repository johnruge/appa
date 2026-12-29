"""Fixtures for the API tests: the seeded board behind the real app, as appa_web."""

import pytest
from starlette.testclient import TestClient
from webseed import seed


@pytest.fixture
def site(pg, monkeypatch):
    """The seeded board behind the real app, connected as appa_web. Returns a client with .ids."""
    from appa.web import api, create_app

    ids = seed(pg)
    pg.use(monkeypatch, "web")
    api.job_stats._value = None
    api.place_list._value = None
    c = TestClient(create_app(trusted=()), client=("203.0.113.9", 40000))
    c.ids = ids
    c.pg = pg
    yield c
    c.close()


@pytest.fixture
def web_conn(pg):
    """A direct connection as appa_web."""
    c = pg.connect("web")
    yield c
    c.close()
