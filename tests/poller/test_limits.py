"""Politeness: turns per host shared through fetch_limits, pauses after 429/403."""

from datetime import timedelta

import httpx
import pytest
from pollhelp import add_board, gh, read

from appa.poller import limits
from appa.poller.config import Settings
from appa.sources import http


def _row(pg, host):
    """The host's fetch_limits row, with times relative to the database clock."""
    with pg.connect() as c:
        return c.execute(
            # Epochs are subtracted, not timestamps: paused_until starts at -infinity, and Postgres before 17
            # refuses to subtract an infinite timestamp.
            "SELECT extract(epoch FROM next_at) - extract(epoch FROM now()) AS next_in, "
            "extract(epoch FROM paused_until) - extract(epoch FROM now()) AS paused_for "
            "FROM fetch_limits WHERE host = %s",
            (host,),
        ).fetchone()


def test_turns_on_one_host_are_spaced_by_its_gap(poller, pg):
    poller.settings.host_gaps = (("slow.example", 30.0),)
    waits = []
    poller.limiter.sleep = waits.append  # record each wait instead of sleeping, so a slow machine can't skew it
    for _ in range(3):
        poller.limiter.wait_turn("slow.example")
    # nobody sleeps, so turns stack up: the 2nd waits one gap, the 3rd two
    assert len(waits) == 2 and 29 < waits[0] <= 30 and 59 < waits[1] <= 60
    poller.limiter.wait_turn("other.example")  # other hosts aren't held up
    assert len(waits) == 2
    assert float(_row(pg, "slow.example")["next_in"]) > 60


def test_a_429_pauses_the_host_for_at_least_ten_minutes(poller, pg, web, board):
    web.routes["https://api.fake.example/"] = httpx.Response(429, headers={"retry-after": "5"})
    sid = add_board(pg)
    board.jobs["acme"] = lambda: http.get_json("https://api.fake.example/boards/acme")
    r = read(poller, sid)
    assert r["error"] == "http_429"
    assert float(_row(pg, "api.fake.example")["paused_for"]) >= 590
    # The next request to that host doesn't go out at all, and the read isn't counted as a failure.
    n = len(web.calls)
    r = read(poller, sid)
    assert r["error"] == "paused" and len(web.calls) == n
    with pg.connect() as c:
        src = c.execute("SELECT failures, last_error FROM sources WHERE id = %s", (sid,)).fetchone()
    assert src == {"failures": 1, "last_error": "paused"}


def test_a_403_pauses_too_and_a_long_retry_after_is_honored(poller, pg, web):
    web.routes["https://x.example/"] = httpx.Response(403, headers={"retry-after": "3600"})
    with pytest.raises(httpx.HTTPStatusError):
        http.get_json("https://x.example/a")
    assert float(_row(pg, "x.example")["paused_for"]) >= 3590
    with pytest.raises(limits.HostPaused):
        http.get_json("https://x.example/b")


def test_the_pause_is_shared_with_other_processes(poller, pg):
    poller.limiter.pause("shared.example")
    other = limits.Limiter(poller.pool, Settings())  # a second process sees the same table
    assert other.paused("shared.example")
    with pytest.raises(limits.HostPaused):
        other.wait_turn("shared.example")


def test_retry_after_reads_seconds_and_dates():
    assert limits.retry_after("120") == 120
    assert limits.retry_after(None) is None and limits.retry_after("soon") is None
    assert 0 <= limits.retry_after("Wed, 21 Oct 2015 07:28:00 GMT") <= 1


def test_transient_failures_are_retried_with_backoff(poller, pg, board):
    pauses = []
    poller.sleep = pauses.append
    poller.settings.retry_pauses = (2.0, 8.0)
    sid = add_board(pg)
    tries = iter([httpx.ReadTimeout("slow"), httpx.ConnectError("down"), [gh(1)]])

    def flaky():
        """Fail twice, then answer."""
        got = next(tries)
        if isinstance(got, Exception):
            raise got
        return got

    board.jobs["acme"] = flaky
    assert read(poller, sid)["seen"] == 1
    assert len(pauses) == 2 and 1.5 <= pauses[0] <= 2.5 and 6 <= pauses[1] <= 10


def test_a_404_is_not_retried(poller, pg, board, web):
    pauses = []
    poller.sleep = pauses.append
    poller.settings.retry_pauses = (2.0,)
    sid = add_board(pg)
    board.jobs["acme"] = lambda: http.get_json("https://gone.example/acme")
    assert read(poller, sid)["error"] == "http_404"
    assert pauses == []


def test_install_wraps_the_existing_transport_and_uninstall_restores_it(pg, web):
    from psycopg_pool import ConnectionPool

    before = http._transport
    with ConnectionPool(pg.poller, min_size=1, max_size=2, open=True) as pool:
        t = limits.install(limits.Limiter(pool, Settings(default_gap=0.001, host_gaps=())))
        assert http._transport is t and t.inner is before
        limits.uninstall(t)
    assert http._transport is before


def test_pause_length_is_bounded():
    s = Settings()
    assert s.min_pause == timedelta(minutes=10) and s.max_pause >= s.min_pause


def test_one_bare_403_does_not_pause_but_a_second_in_the_same_read_does(poller, pg, web, board):
    # Eightfold tenants on the new API answer 403 on the old one; the feed then asks the same host again.
    web.routes["https://co.fake.example/api/old"] = 403
    web.routes["https://co.fake.example/api/new"] = 200
    sid = add_board(pg)

    def fallback():
        """Old endpoint, then the new one on the same host."""
        try:
            http.get_json("https://co.fake.example/api/old")
        except httpx.HTTPStatusError:
            pass
        http.get_json("https://co.fake.example/api/new")
        return [gh(1)]

    board.jobs["acme"] = fallback
    assert read(poller, sid)["ok"]
    assert float(_row(pg, "co.fake.example")["paused_for"] or -1) < 0
    limits.start_read()
    for _ in range(2):
        with pytest.raises(httpx.HTTPStatusError):
            http.get_json("https://co.fake.example/api/old")
    assert float(_row(pg, "co.fake.example")["paused_for"]) >= 590
