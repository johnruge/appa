"""The Door without a database: route lists, who is asking, limits, headers, error hiding, logs."""

import logging

import psycopg
import pytest
from fastapi import FastAPI, Request
from psycopg_pool import PoolTimeout
from starlette.responses import JSONResponse
from starlette.testclient import TestClient

from appa.web import create_app, door
from appa.web.app import build_api
from appa.web.door import PUBLIC, Door, RouteNotListed, check_routes, client_key, trusted_from_env
from appa.web.limits import Limiter
from appa.web.metrics import Metrics

INTERNAL_DETAIL = "internal detail: SELECT * FROM job_text in /Users/someone/appa/store/db.py"


def client(app, ip="203.0.113.9") -> TestClient:
    """A test client whose requests come from ip."""
    return TestClient(app, client=(ip, 40000))


def extra(routes: dict, public: dict | None = None, protected=frozenset(), **kw) -> Door:
    """The real API plus extra test routes, behind a Door that lists them."""
    api = build_api()
    for path, handler in routes.items():
        api.add_api_route(path, handler, methods=["GET"])
    listed = {**PUBLIC, **(public or {f"GET {p}": ((1000, 60),) for p in routes if f"GET {p}" not in protected})}
    return Door(api, public=listed, protected=protected, **kw)


# ---- the route lists ----------------------------------------------------------------------------------


def test_the_real_app_starts_and_every_route_is_listed():
    app = create_app(trusted=())
    names = {r.name for r in app.routes}
    assert names == set(PUBLIC)
    assert all(r.public and r.limits for r in app.routes)


def test_an_unlisted_route_stops_the_app():
    api = build_api()
    api.add_api_route("/api/secret", lambda: {}, methods=["GET"])
    with pytest.raises(RouteNotListed, match="GET /api/secret"):
        Door(api)


def test_framework_pages_are_not_routes_we_listed():
    api = FastAPI()  # with its default /docs, /redoc and /openapi.json
    with pytest.raises(RouteNotListed, match="docs"):
        check_routes(api, public={})


def test_a_public_route_needs_a_rate_limit():
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    api.add_api_route("/x", lambda: {}, methods=["GET"])
    with pytest.raises(RouteNotListed, match="no rate limit"):
        check_routes(api, public={"GET /x": ()})


def test_a_listed_route_with_another_method_is_still_unlisted():
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    api.add_api_route("/api/jobs", lambda: {}, methods=["POST"])
    with pytest.raises(RouteNotListed, match="POST /api/jobs"):
        check_routes(api)


def test_protected_routes_need_an_account():
    app = extra({"/api/mine": lambda: {"private": True}}, protected=frozenset({"GET /api/mine"}))
    r = client(app).get("/api/mine")
    assert r.status_code == 401
    assert r.json() == {"error": {"code": "account_needed", "message": "This needs an account."}}


def test_unknown_addresses_are_404_in_our_shape():
    c = client(create_app(trusted=()))
    for path in ("/", "/api", "/api/jobs/", "/docs", "/openapi.json", "/api/jobs/1/extra", "/.env"):
        r = c.get(path)
        assert r.status_code == 404, path
        assert r.json()["error"]["code"] == "not_found"


def test_only_get_is_answered():
    c = client(create_app(trusted=()))
    for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"):
        r = c.request(method, "/api/jobs")
        assert r.status_code == 405, method
        assert r.headers["allow"] == "GET"


# ---- who is asking -------------------------------------------------------------------------------------


def scope(ip, xff=None):
    """A minimal ASGI scope from ip, with an optional X-Forwarded-For header."""
    headers = [(b"x-forwarded-for", xff.encode())] if xff is not None else []
    return {"client": (ip, 1234), "headers": headers}


def test_addresses_are_grouped_by_24_and_64():
    assert client_key(scope("198.51.100.7")) == "198.51.100.0/24"
    assert client_key(scope("198.51.100.250")) == "198.51.100.0/24"
    assert client_key(scope("2001:db8:1:2:aaaa::1")) == "2001:db8:1:2::/64"
    assert client_key(scope("2001:db8:1:2:ffff::9")) == "2001:db8:1:2::/64"
    assert client_key(scope("::ffff:198.51.100.7")) == "198.51.100.0/24"
    assert client_key(scope("fe80::1%eth0")) == "fe80::/64"
    assert client_key(scope("testclient")) == "unknown"
    assert client_key({"headers": []}) == "unknown"


def test_forwarded_for_is_believed_only_from_the_proxy():
    caddy = trusted_from_env("172.31.240.2")
    # From Caddy: the last entry is the real visitor; earlier ones may be forged.
    assert client_key(scope("172.31.240.2", "1.2.3.4"), caddy) == "1.2.3.0/24"
    assert client_key(scope("172.31.240.2", "9.9.9.9, 1.2.3.4"), caddy) == "1.2.3.0/24"
    assert client_key(scope("172.31.240.2", "garbage"), caddy) == "unknown"
    # From anyone else the header is ignored.
    assert client_key(scope("203.0.113.5", "1.2.3.4"), caddy) == "203.0.113.0/24"
    assert client_key(scope("203.0.113.5", "1.2.3.4"), ()) == "203.0.113.0/24"
    # No header from Caddy: Caddy itself.
    assert client_key(scope("172.31.240.2"), caddy) == "172.31.240.0/24"


def test_trusted_proxy_setting_is_checked():
    assert trusted_from_env("") == ()
    assert len(trusted_from_env("172.31.240.2, 10.0.0.0/8, ::1")) == 3
    with pytest.raises(ValueError, match="IP addresses"):
        trusted_from_env("caddy")
    with pytest.raises(ValueError, match="every address"):
        trusted_from_env("0.0.0.0/0")
    with pytest.raises(ValueError, match="every address"):
        trusted_from_env("::/0")


def test_a_bad_trusted_proxy_setting_stops_the_app(monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY", "not-an-ip")
    with pytest.raises(ValueError):
        create_app()


# ---- limits --------------------------------------------------------------------------------------------


class Clock:
    """A clock the test moves by hand."""

    def __init__(self):
        """Start at zero."""
        self.t = 0.0

    def __call__(self):
        """The current time."""
        return self.t


def test_limiter_allows_a_burst_then_refills():
    clock = Clock()
    lim = Limiter(3, 60, clock=clock)
    assert [lim.allow("a") for _ in range(4)] == [True, True, True, False]
    assert lim.allow("b")  # someone else has their own allowance
    clock.t = 19
    assert not lim.allow("a")
    clock.t = 21  # one request refills every 20 s
    assert lim.allow("a")
    assert not lim.allow("a")


def test_a_flood_of_visitors_locks_nobody_out():
    clock = Clock()
    lim = Limiter(1, 60, clock=clock, max_tracked=100)
    for i in range(1000):
        clock.t += 0.001
        assert lim.allow(f"visitor {i}")
    assert len(lim) <= 100


def test_the_overall_limit_answers_429_with_retry_after():
    app = extra({"/ping": lambda: {"ok": True}}, overall=(5, 60))
    c = client(app)
    codes = [c.get("/ping").status_code for _ in range(7)]
    assert codes == [200] * 5 + [429] * 2
    r = c.get("/ping")
    assert r.json()["error"]["code"] == "slow_down"
    assert r.headers["retry-after"] == "60"
    assert r.headers["cache-control"] == "no-store"
    assert client(app, "198.51.100.1").get("/ping").status_code == 200  # another network is unaffected


def test_each_route_has_its_own_limit():
    app = extra({"/a": lambda: {}, "/b": lambda: {}}, public={"GET /a": ((2, 60),), "GET /b": ((50, 60),)})
    c = client(app)
    assert [c.get("/a").status_code for _ in range(3)] == [200, 200, 429]
    assert c.get("/b").status_code == 200


def test_a_whole_24_shares_one_allowance_and_so_does_a_64():
    app = extra({"/a": lambda: {}}, public={"GET /a": ((2, 60),)})
    assert client(app, "192.0.2.1").get("/a").status_code == 200
    assert client(app, "192.0.2.200").get("/a").status_code == 200
    assert client(app, "192.0.2.77").get("/a").status_code == 429
    assert client(app, "2001:db8::1").get("/a").status_code == 200
    assert client(app, "2001:db8::ffff:1").get("/a").status_code == 200
    assert client(app, "2001:db8::abcd").get("/a").status_code == 429


def test_forged_forwarded_for_does_not_escape_the_limit():
    app = extra({"/a": lambda: {}}, public={"GET /a": ((2, 60),)}, trusted=trusted_from_env("10.0.0.2"))
    c = client(app, "203.0.113.9")
    codes = [c.get("/a", headers={"X-Forwarded-For": f"{i}.1.1.1"}).status_code for i in range(1, 5)]
    assert codes == [200, 200, 429, 429]
    # Through Caddy, each real visitor counts on their own.
    caddy = client(app, "10.0.0.2")
    assert caddy.get("/a", headers={"X-Forwarded-For": "8.8.8.8"}).status_code == 200
    assert caddy.get("/a", headers={"X-Forwarded-For": "9.9.9.9"}).status_code == 200


def test_every_public_route_has_a_minute_limit():
    for name, limits in PUBLIC.items():
        assert any(per <= 60 for _, per in limits), name


# ---- headers, CORS, sizes -------------------------------------------------------------------------------


def test_security_headers_on_every_reply_and_no_cors_ever():
    def leaky():
        """A route that tries to allow another site to read it."""
        return JSONResponse({}, headers={"Access-Control-Allow-Origin": "https://evil.example", "Server": "x"})

    app = extra({"/leaky": leaky})
    c = client(app)
    for path in ("/leaky", "/nope", "/api/jobs?bad=1"):
        r = c.get(path, headers={"Origin": "https://evil.example"})
        assert not [h for h in r.headers if h.lower().startswith("access-control-")], path
        assert "server" not in r.headers
        for name, value in door.SECURITY_HEADERS.items():
            assert r.headers[name] == value, (path, name)
        assert r.headers["cache-control"]
    r = c.options("/api/jobs", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert r.status_code == 405
    assert not [h for h in r.headers if h.lower().startswith("access-control-")]


def test_a_very_long_address_is_refused():
    c = client(create_app(trusted=()))
    r = c.get("/api/jobs?q=" + "a" * 3000)
    assert r.status_code == 414
    assert r.json()["error"]["code"] == "too_long"


# ---- errors reveal nothing -------------------------------------------------------------------------------


def test_errors_reveal_nothing(caplog):
    def boom():
        """A route that fails with a revealing message."""
        raise RuntimeError(INTERNAL_DETAIL)

    def no_pool():
        """A route whose database pool is full."""
        raise PoolTimeout(INTERNAL_DETAIL)

    def slow():
        """A route whose query hit the statement timeout."""
        raise psycopg.errors.QueryCanceled(INTERNAL_DETAIL)

    def down():
        """A route whose database is down."""
        raise psycopg.OperationalError(INTERNAL_DETAIL)

    async def boom_async(request: Request):
        """An async route that fails."""
        raise ValueError(INTERNAL_DETAIL)

    app = extra({"/boom": boom, "/pool": no_pool, "/slow": slow, "/down": down, "/aboom": boom_async})
    c = client(app)
    expect = {"/boom": (500, "internal"), "/pool": (503, "busy"), "/slow": (503, "too_slow")}
    expect |= {"/down": (503, "unavailable"), "/aboom": (500, "internal")}
    with caplog.at_level(logging.INFO, logger="appa.web"):
        for path, (status, code) in expect.items():
            r = c.get(path + "?q=private+words")
            assert r.status_code == status, path
            assert r.headers["content-type"] == "application/json"
            assert list(r.json()) == ["error"]
            assert r.json()["error"]["code"] == code
            for leak in ("SELECT", "job_text", "Traceback", "/Users", "RuntimeError", "psycopg"):
                assert leak not in r.text, (path, leak)
    logs = caplog.text
    assert "RuntimeError" in logs  # the server log says what failed...
    assert "SELECT" not in logs and "private" not in logs  # ...but never the message or the query
    assert "203.0.113" not in logs


def test_health_without_a_database_says_only_unavailable(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    from appa.store import db

    db.close()
    r = client(create_app(trusted=())).get("/health")
    assert r.status_code == 503
    assert r.json() == {"error": {"code": "unavailable", "message": "The site can't reach its database right now."}}


def test_request_logs_have_no_query_strings_or_addresses(caplog):
    app = extra({"/api/thing/{id}": lambda id: {"id": id}}, public={"GET /api/thing/{id}": ((100, 60),)})
    with caplog.at_level(logging.INFO, logger="appa.web"):
        client(app, "198.51.100.23").get("/api/thing/12345?q=my+secret+search")
        client(app, "198.51.100.23").get("/no/such/place?q=other")
    lines = [r.getMessage() for r in caplog.records]
    assert any(line.startswith("GET /api/thing/{id} 200 ") and line.endswith("ms") for line in lines)
    assert any(line.startswith("GET - 404 ") for line in lines)
    text = "\n".join(lines)
    for leak in ("secret", "12345", "198.51.100", "no/such", "q="):
        assert leak not in text, leak


# ---- metrics ---------------------------------------------------------------------------------------------


def test_metrics_count_outcomes_and_latency():
    m = Metrics()
    assert m.snapshot()["latency_ms"] == {"p50": None, "p95": None}
    for ms in [1] * 90 + [100] * 10:
        m.record(200, ms)
    m.record(404, 1)
    m.record(429, 1)
    m.record(500, 1)
    s = m.snapshot()
    assert (s["requests"], s["client_errors"], s["rate_limited"], s["errors"]) == (103, 1, 1, 1)
    assert 1 <= s["latency_ms"]["p50"] <= 1.25
    assert 100 <= s["latency_ms"]["p95"] <= 125


def test_the_door_counts_every_request():
    metrics = Metrics()
    app = extra({"/ping": lambda: {}}, metrics=metrics)
    c = client(app)
    c.get("/ping")
    c.get("/nope")
    c.post("/ping")
    s = metrics.snapshot()
    assert s["requests"] == 3 and s["client_errors"] == 2
