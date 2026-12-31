"""Politeness: turns per host shared through fetch_limits, pauses after 429/403 and browser checks."""

import dataclasses
import json
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import httpx
import pytest
from pollhelp import add_board, add_list, gh, read

from appa import feeds
from appa.feeds import Listing
from appa.poller import checks, describe, limits
from appa.poller.config import Settings
from appa.sources import http
from appa.sources.http import check_url

CHECK = {"cf-mitigated": "challenge"}  # comes with Cloudflare's "enable JavaScript" page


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


def _end_pause(pg, host, hours_ago=0):
    """Make the host's pause end now, or some hours ago."""
    with pg.connect() as c:
        c.execute(
            "UPDATE fetch_limits SET paused_until = now() - make_interval(hours => %s) WHERE host = %s",
            (hours_ago, host),
        )


def _source(pg, sid):
    """What the poller keeps about a source's failures, and when it reads it next."""
    with pg.connect() as c:
        return c.execute(
            "SELECT failures, enabled, last_error, next_poll_at FROM sources WHERE id = %s", (sid,)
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
    assert src == {"failures": 0, "last_error": "paused"}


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


def test_a_taken_down_workday_posting_does_not_pause_its_server(poller, pg, web):
    # Workday's own answer about one posting (JSON), many times over, against a refusal by the server (a web page).
    gone = httpx.Response(403, json={"errorCode": "S22", "httpStatus": 403, "message": "permission denied"})
    web.routes["https://acme.wd12.myworkdayjobs.com/"] = gone
    web.routes["https://acme.wd10.myworkdayjobs.com/"] = httpx.Response(403, html="<h1>Forbidden</h1>")
    limits.start_read()
    for host in ("wd12", "wd10"):
        for n in range(3 if host == "wd12" else 2):
            with pytest.raises(httpx.HTTPStatusError):
                http.get_json(f"https://acme.{host}.myworkdayjobs.com/wday/cxs/acme/jobs/job/{n}")
    assert float(_row(pg, "wd12.myworkdayjobs.com")["paused_for"] or -1) < 0
    assert float(_row(pg, "wd10.myworkdayjobs.com")["paused_for"]) >= 590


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


@pytest.mark.parametrize(
    "status, headers",
    [(429, CHECK), (403, CHECK), (202, {"x-amzn-waf-action": "challenge"}), (405, {"x-amzn-waf-action": "captcha"})],
)
def test_each_browser_check_in_a_row_pauses_the_host_for_longer(poller, pg, web, status, headers):
    def ask() -> int:
        """Ask while the site shows its check; returns how many minutes the host is paused for."""
        web.routes["https://x.example/"] = httpx.Response(status, headers=headers)
        with pytest.raises(httpx.HTTPError):
            http.get_json("https://x.example/jobs")
        minutes = round(float(_row(pg, "x.example")["paused_for"]) / 60)
        _end_pause(pg, "x.example")
        return minutes

    assert [ask() for _ in range(10)] == [10, 20, 40, 80, 160, 320, 640, 1280, 24 * 60, 24 * 60]
    web.routes["https://x.example/"] = 200
    http.get_json("https://x.example/jobs")
    http.get_json("https://x.example/jobs")  # open again, for everyone
    assert ask() == 10


def test_workers_who_meet_a_check_together_count_it_once_and_then_send_one_request(poller, pg, web):
    asked, together = [], threading.Barrier(4)

    def site(request):
        """Show a check: at first once four requests are out, then after a moment in which others could ask."""
        asked.append(request)
        if len(asked) <= 4:
            together.wait(5)
        else:
            time.sleep(0.2)
        return httpx.Response(429, headers=CHECK)

    def all_ask() -> int:
        """Four workers ask at once; returns how many minutes the site is then paused for."""
        with ThreadPoolExecutor(4) as ex:
            answers = [ex.submit(http.get_json, f"https://x.example/{n}") for n in range(4)]
        assert all(isinstance(a.exception(), httpx.HTTPError) for a in answers)
        return round(float(_row(pg, "x.example")["paused_for"]) / 60)

    poller.transport.inner = httpx.MockTransport(site)
    assert all_ask() == 10 and len(asked) == 4
    _end_pause(pg, "x.example")
    assert all_ask() == 20 and len(asked) == 5


def test_a_turn_booked_before_a_pause_is_not_used(poller, pg, web):
    web.routes["https://x.example/"] = 200
    poller.settings.default_gap = 30
    http.get_json("https://x.example/1")
    poller.limiter.sleep = lambda s: poller.limiter.pause("x.example")  # it is paused while the next one waits
    with pytest.raises(limits.HostPaused):
        http.get_json("https://x.example/2")
    assert web.calls == ["https://x.example/1"]


def test_a_board_waits_for_the_end_of_its_sites_pause_and_never_counts_as_failing(poller, pg, web, board, clock):
    web.routes["https://api.fake.example/"] = httpx.Response(403, headers=CHECK)
    sid = add_board(pg)
    board.jobs["acme"] = lambda: http.get_json("https://api.fake.example/boards/acme")
    for _ in range(poller.settings.disable_after):
        _end_pause(pg, "api.fake.example")
        assert read(poller, sid)["error"] == "challenge"
    asked = len(web.calls)
    assert read(poller, sid)["error"] == "paused" and len(web.calls) == asked
    src = _source(pg, sid)
    assert src["enabled"] and src["failures"] == 0
    wait, day = src["next_poll_at"] - clock.now, timedelta(days=1)
    assert day - timedelta(minutes=1) < wait <= day + poller.settings.pause_spread
    assert src["last_error"] == "challenge"  # its own last answer


def test_one_board_that_always_shows_the_check_does_not_close_its_server_for_the_others(poller, pg, web, board, clock):
    web.routes["https://api.fake.example/boards/bad"] = httpx.Response(429, headers=CHECK)
    web.routes["https://api.fake.example/boards/good"] = 200
    bad, good = add_board(pg, slug="bad"), add_board(pg, slug="good")
    board.jobs["bad"] = lambda: http.get_json("https://api.fake.example/boards/bad")
    board.jobs["good"] = lambda: http.get_json("https://api.fake.example/boards/good") and []
    assert read(poller, bad)["error"] == "challenge"
    assert read(poller, good)["error"] == "paused"
    ends = clock.now + timedelta(minutes=10)
    assert _source(pg, good)["next_poll_at"] < ends + poller.settings.pause_spread
    assert _source(pg, bad)["next_poll_at"] > clock.now + timedelta(hours=5)  # so the good one asks first...
    _end_pause(pg, "api.fake.example")
    assert read(poller, good)["ok"] and not limits.Limiter(poller.pool, poller.settings).paused("api.fake.example")
    assert read(poller, bad)["error"] == "challenge"  # ...and this counts as a first check again
    assert round(float(_row(pg, "api.fake.example")["paused_for"]) / 60) == 10


def test_a_site_that_showed_a_check_and_then_stops_answering_counts_as_failing(poller, pg, web, board):
    def gone(request):
        raise httpx.ConnectError("no answer")

    web.routes["https://api.fake.example/"] = httpx.Response(403, headers=CHECK)
    sid = add_board(pg)
    board.jobs["acme"] = lambda: http.get_json("https://api.fake.example/boards/acme")
    assert read(poller, sid)["error"] == "challenge"
    _end_pause(pg, "api.fake.example")
    poller.settings.retry_pauses = (2.0, 8.0)
    poller.transport.inner = httpx.MockTransport(gone)
    assert read(poller, sid)["error"] == "network" and _source(pg, sid)["failures"] == 1


def test_a_check_lasts_as_long_as_the_site_asks_and_a_redirect_ends_it(poller, pg, web):
    web.routes["https://x.example/"] = httpx.Response(429, headers=CHECK | {"retry-after": "7200"})
    with pytest.raises(limits.Challenged):
        http.get_json("https://x.example/jobs")
    assert round(float(_row(pg, "x.example")["paused_for"]) / 60) == 120
    _end_pause(pg, "x.example")
    web.routes["https://x.example/"] = httpx.Response(302, headers={"location": "https://y.example/jobs"})
    web.routes["https://y.example/"] = 200
    http.get_json("https://x.example/jobs")
    web.routes["https://x.example/"] = httpx.Response(429, headers=CHECK)
    with pytest.raises(limits.Challenged):
        http.get_json("https://x.example/jobs")
    assert round(float(_row(pg, "x.example")["paused_for"]) / 60) == 10


def test_a_job_is_not_given_up_because_its_site_shows_a_check(poller, pg, web, board, clock, monkeypatch):
    web.routes["https://job-boards.greenhouse.io/"] = httpx.Response(403, headers=CHECK)
    ask = dataclasses.replace(board.feed, describe=lambda listing: http.get_text(listing.url)[0])
    monkeypatch.setitem(feeds.BOARDS, "fakeats", ask)
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1)]
    read(poller, sid)
    for n in range(poller.settings.describe_tries):
        assert poller.describe_queue() == 0 and len(web.calls) == n + 1
        clock.advance(hours=7)
        assert poller.describe_queue() == 0 and len(web.calls) == n + 1
        _end_pause(pg, "job-boards.greenhouse.io", hours_ago=2)
    web.routes["https://job-boards.greenhouse.io/"] = httpx.Response(200, text="Entry-level role.")
    assert poller.describe_queue() == 1


def test_after_two_checks_boards_ask_before_pages_and_the_pages_of_a_refused_board_come_last(
    poller, pg, web, board, clock
):
    server = "https://{}.wd9.myworkdayjobs.com/"
    ids = {}

    def jobs_of(slug):
        """The board's one posting, after asking its site."""
        http.get_json(server.format(slug) + "jobs")
        url = server.format(slug) + "job/1"
        return [Listing(company=slug, title="Analyst", url=url, ats="workday", ats_job_id=slug, location="Austin, TX")]

    for slug in ("shut", "open"):
        web.routes[server.format(slug)] = 200
        ids[slug] = add_board(pg, slug=slug)
        board.jobs[slug] = lambda slug=slug: jobs_of(slug)
        assert read(poller, ids[slug])["ok"]

    def due() -> list[str]:
        """The boards whose pages may be asked for now, in order."""
        found = describe.due(poller.pool, poller.settings, clock.now)
        clock.advance(hours=1)  # past the lease, so that the next look finds them again
        return [j["company"].lower() for j in found]

    host, soon = "wd9.myworkdayjobs.com", dataclasses.replace(poller.settings, check_every=timedelta(0))
    assert sorted(due()) == ["open", "shut"]
    web.routes[server.format("shut")] = httpx.Response(429, headers=CHECK)
    assert read(poller, ids["shut"])["error"] == "challenge"
    assert due() == [] == checks.due(poller.pool, soon, clock.now)
    _end_pause(pg, host)
    assert due() == ["open", "shut"]  # one check may be chance
    assert read(poller, ids["shut"])["error"] == "challenge"
    _end_pause(pg, host)
    assert due() == [] == checks.due(poller.pool, soon, clock.now)
    _end_pause(pg, host, hours_ago=2)  # no board was let in
    assert due() == ["open", "shut"]
    _end_pause(pg, host)
    assert read(poller, ids["open"])["ok"]
    assert due() == ["open", "shut"]


def test_a_link_that_was_not_asked_because_its_site_shows_checks_is_due_again(poller, pg, web, lst, clock):
    sid = add_list(pg)
    lst.rows = [gh(1), gh(2), gh(3)]
    read(poller, sid)
    clock.advance(days=8)
    asked = []

    def site(request):
        """The site shows its check to the first request; the others are held back."""
        asked.append(request)
        return httpx.Response(403, headers=CHECK)

    poller.transport.inner = httpx.MockTransport(site)
    poller.settings.workers = 1
    assert poller.check_links()["checked"] == 1 == len(asked)
    assert poller.check_links()["checked"] == 0  # they wait for the site
    poller.transport.inner = httpx.MockTransport(lambda request: httpx.Response(200, text="Analyst"))
    _end_pause(pg, "job-boards.greenhouse.io")
    assert poller.check_links()["checked"] == 2


def test_a_link_that_leads_to_a_paused_site_is_not_asked_again_in_each_round(poller, pg, lst, clock):
    sid = add_list(pg)
    lst.rows = [gh(1)]
    read(poller, sid)
    clock.advance(days=8)
    poller.limiter.pause("moved.example")
    asked = []

    def site(request):
        """The link sends us on to another site."""
        asked.append(request)
        return httpx.Response(302, headers={"location": "https://moved.example/1"})

    poller.transport.inner = httpx.MockTransport(site)
    for _ in range(3):
        poller.check_links()
    assert len(asked) == 1


def test_a_later_page_that_is_refused_does_not_lose_the_first_ones(poller, pg, clock, monkeypatch):
    from appa.feeds.boards import workday

    monkeypatch.setattr(workday.time, "sleep", lambda s: None)
    let_in = [9]  # how many more requests the site answers
    posted = {n: f"Posted {n // 20 * 5 + 2} Days Ago" for n in range(60)}

    def site(request):
        """A board of three pages, newest first."""
        let_in[0] -= 1
        if let_in[0] < 0:
            return httpx.Response(429, headers=CHECK)
        first = json.loads(request.content)["offset"]
        rows = [
            {"title": f"Analyst {n}", "externalPath": f"/job/Austin/A_{n}", "postedOn": posted[n]}
            for n in posted if first <= n < first + 20
        ]  # fmt: skip
        return httpx.Response(200, json={"total": 60, "jobPostings": rows})

    poller.transport.inner = httpx.MockTransport(site)
    sid = add_board(pg, slug="acme:wd9:Jobs", ats="workday")

    def again(answers: int) -> dict:
        """One read, with this many answers from the site (the first only gives the board's countries)."""
        let_in[0] = answers
        _end_pause(pg, "wd9.myworkdayjobs.com")
        return read(poller, sid)

    assert again(2)["error"] == "challenge"  # a first read has to know which postings are old
    assert again(4)["seen"] == 60
    clock.advance(days=3)
    got = again(2)
    assert got["ok"] and got["seen"] == 20 and got["closed"] == 0
    assert _row(pg, "wd9.myworkdayjobs.com")["paused_for"] > 500  # and the server is left alone all the same
    with pg.connect() as c:
        src = c.execute("SELECT last_count, last_error, last_ok_at FROM sources WHERE id = %s", (sid,)).fetchone()
    assert src["last_count"] == 60 and src["last_error"] == "challenge"
    assert src["last_ok_at"] == clock.now - timedelta(
        days=3
    )  # so what a later read finds has its own date, not today's


def test_a_host_name_that_does_not_exist_has_an_error_of_its_own(poller, pg, board, clock, monkeypatch):
    real = socket.getaddrinfo

    def resolve(host, *args, **kw):
        """DNS, where gone.example doesn't exist."""
        if host == "gone.example":
            raise socket.gaierror(socket.EAI_NONAME, "not known")
        return real(host, *args, **kw)

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(http, "check_url", check_url)  # the real one, which the `web` fixture replaced
    sid = add_board(pg)
    board.jobs["acme"] = lambda: http.get_json("https://gone.example/boards/acme")
    assert read(poller, sid)["error"] == "no_address"
    src = _source(pg, sid)
    assert src["failures"] == 1 and src["next_poll_at"] == clock.now + timedelta(hours=6)
    with pytest.raises(http.BlockedURL):  # and still never fetched
        http.check_url("https://gone.example/")


def test_a_strict_eightfold_site_keeps_its_first_pages_and_leaves_the_others_alone(poller, pg, clock, monkeypatch):
    from appa.feeds.boards import eightfold

    monkeypatch.setattr(eightfold.time, "sleep", lambda s: None)
    pages = {"strict.eightfold.ai": 3, "easy.eightfold.ai": 9}  # how many pages each site gives
    day = int((clock.now - timedelta(days=60)).timestamp())

    def site(request):
        """Four full pages and one short one, each posting 60 days old."""
        start, host = int(request.url.params["start"]), request.url.host
        if start // 10 >= pages[host]:
            return httpx.Response(429)
        rows = [
            {"id": 1000 + n, "name": f"Analyst {n}", "location": "Austin,Texas,United States of America", "t_create": day}
            for n in range(start, min(start + 10, 45))
        ]  # fmt: skip
        return httpx.Response(200, json={"positions": rows, "count": 45})

    poller.transport.inner = httpx.MockTransport(site)
    strict = add_board(pg, slug="strict:strict.com", ats="eightfold")
    easy = add_board(pg, slug="easy:easy.com", ats="eightfold")
    got = read(poller, strict)
    assert got["ok"] and got["seen"] == 30 and got["closed"] == 0
    assert _row(pg, "strict.eightfold.ai")["paused_for"] > 500
    assert read(poller, easy)["seen"] == 45  # the pause is only the strict site's own
    with pg.connect() as c:
        src = c.execute("SELECT last_ok_at, last_error FROM sources WHERE id = %s", (strict,)).fetchone()
        assert src["last_ok_at"] is None and src["last_error"] == "paused"
    pages["strict.eightfold.ai"] = 4
    _end_pause(pg, "strict.eightfold.ai")
    clock.advance(hours=7)
    assert read(poller, strict)["new"] == 10
    with pg.connect() as c:  # old postings found by a later read don't pass for new ones
        late = c.execute("SELECT max(dropped_at) AS d FROM jobs WHERE url LIKE '%strict%'").fetchone()["d"]
    assert late < clock.now - timedelta(days=50)


def test_two_403s_from_one_eightfold_site_pause_them_all(poller, pg, web):
    web.routes["https://one.eightfold.ai"] = 403
    web.routes["https://two.eightfold.ai"] = 200
    limits.start_read()
    for _ in range(2):
        with pytest.raises(httpx.HTTPStatusError):
            http.get_json("https://one.eightfold.ai/api/x")
    with pytest.raises(limits.HostPaused):
        http.get_json("https://two.eightfold.ai/api/x")


def _limit(pg, host):
    """What was learned about the host."""
    with pg.connect() as c:
        return c.execute(
            "SELECT asked, allowance, refusals FROM fetch_limits WHERE host = %s", (host,)
        ).fetchone()  # fmt: skip


def _age(pg, host, hours):
    """Let hours pass for this host: everything noted about it moves that far into the past."""
    with pg.connect() as c:
        c.execute(
            """
            UPDATE fetch_limits SET next_at = next_at - make_interval(hours => %(h)s),
              paused_until = paused_until - make_interval(hours => %(h)s), hour_from = hour_from - make_interval(hours => %(h)s),
              refused_until = refused_until - make_interval(hours => %(h)s) WHERE host = %(host)s
            """,
            {"h": hours, "host": host},
        )


def _ask(poller, host, times):
    """This many turns, without waiting for them."""
    poller.limiter.sleep = lambda s: None
    for _ in range(times):
        poller.limiter.wait_turn(host)


def test_each_refusal_in_a_row_doubles_the_pause_up_to_a_day(poller, pg):
    lengths = []
    for _ in range(9):
        _ask(poller, "no.example", 1)
        poller.limiter.pause("no.example")
        lengths.append(round(float(_row(pg, "no.example")["paused_for"]) / 60))
        _age(pg, "no.example", lengths[-1] // 60 + 1)
    assert lengths == [10, 20, 40, 80, 160, 320, 640, 1280, 1440]
    for _ in range(2):  # a good hour, and the next begins
        _ask(poller, "no.example", 1)
        _age(pg, "no.example", 1)
    poller.limiter.pause("no.example")
    assert round(float(_row(pg, "no.example")["paused_for"]) / 60) == 10


def test_a_healthy_site_that_refuses_now_and_then_keeps_its_speed(poller, pg):
    host = "boards-api.example"
    for _ in range(6):  # one refusal, and hours of good answers before the next
        for _ in range(3):
            _ask(poller, host, 30)
            _age(pg, host, 1)
        poller.limiter.pause(host)
        assert round(float(_row(pg, host)["paused_for"]) / 60) == 10
        assert _limit(pg, host)["allowance"] is None
        _age(pg, host, 1)


def test_requests_refused_together_count_once_and_a_longer_wait_is_still_honored(poller, pg):
    poller.limiter.pause("busy.example")
    poller.limiter.pause("busy.example")
    assert _limit(pg, "busy.example")["refusals"] == 1
    assert float(_row(pg, "busy.example")["paused_for"]) <= 600
    poller.limiter.pause("busy.example", 3600)
    assert float(_row(pg, "busy.example")["paused_for"]) > 3500


def test_a_site_that_refuses_twice_gets_an_allowance_that_follows_what_it_accepts(poller, pg):
    host = "strict.example"
    _ask(poller, host, 51)
    poller.limiter.pause(host)
    assert _limit(pg, host)["allowance"] is None  # once can be chance
    _age(pg, host, 3)
    _ask(poller, host, 1)
    poller.limiter.pause(host)  # its first answer after a long rest: the 50 of before still count
    assert _limit(pg, host)["allowance"] == 40
    _age(pg, host, 2)
    _ask(poller, host, 40)
    with pytest.raises(limits.HostPaused) as e:  # the site isn't asked again: this wait is ours
        poller.limiter.wait_turn(host)
    assert 3400 < e.value.left <= 3600 and _limit(pg, host)["refusals"] == 2
    _age(pg, host, 1)
    _ask(poller, host, 50)
    assert _limit(pg, host) == {"asked": 50, "allowance": 50, "refusals": 0}
    poller.limiter.pause(host)
    assert _limit(pg, host)["allowance"] == 25  # it refused within its allowance
    _age(pg, host, 24 * 8)
    _ask(poller, host, 80)
    assert _limit(pg, host) == {"asked": 80, "allowance": None, "refusals": 0}


def _allow(pg, host, allowance):
    """Give a host this hourly allowance, nothing of it used."""
    with pg.connect() as c:
        c.execute(
            "INSERT INTO fetch_limits (host, allowance, refused_until) VALUES (%s, %s, now() - interval '2 hours')",
            (host, allowance),
        )


def test_single_job_pages_leave_half_of_the_allowance_to_boards(poller, pg):
    _allow(pg, "small.example", 5)
    limits.start_read(single=True)
    _ask(poller, "small.example", 3)
    with pytest.raises(limits.HostPaused):
        poller.limiter.wait_turn("small.example")
    with pg.connect() as c:
        assert c.execute(f"SELECT {limits.closed_sql('%s')} AS closed", ("small.example",)).fetchone()["closed"]
    limits.start_read()
    _ask(poller, "small.example", 2)
    with pytest.raises(limits.HostPaused) as e:
        poller.limiter.wait_turn("small.example")
    assert e.value.left > 3000


def test_turns_booked_before_the_allowance_ran_out_are_used(poller, pg):
    host = "line.example"
    _allow(pg, host, 5)
    poller.settings.host_gaps = ((host, 0.2),)

    def one(_):
        """Take a turn; whether the request would have gone out."""
        try:
            poller.limiter.wait_turn(host)
            return True
        except limits.HostPaused:
            return False

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(one, range(8))) == 5


def test_a_good_answer_does_not_end_the_pause_after_a_refusal(poller, pg):
    poller.limiter.pause("both.example")
    poller.limiter.answered("both.example", 0, True)
    assert _row(pg, "both.example")["paused_for"] > 500


def test_an_allowance_never_falls_below_the_least(poller, pg):
    for _ in range(3):
        _ask(poller, "tiny.example", 1)
        poller.limiter.pause("tiny.example")
        _age(pg, "tiny.example", 3)
    assert _limit(pg, "tiny.example")["allowance"] == Settings().allowance_least


def test_a_board_whose_site_says_too_many_requests_waits_for_the_pause_and_never_counts_as_failing(
    poller, pg, web, board
):
    web.routes["https://api.fake.example/"] = 429
    sid = add_board(pg)
    board.jobs["acme"] = lambda: http.get_json("https://api.fake.example/boards/acme")
    assert read(poller, sid)["error"] == "http_429"
    with pg.connect() as c:
        src = c.execute("SELECT failures, enabled, next_poll_at FROM sources WHERE id = %s", (sid,)).fetchone()
    wait = src["next_poll_at"] - poller.clock()
    assert src["failures"] == 0 and src["enabled"] and timedelta(minutes=9) < wait < timedelta(minutes=16)


def _jobs(pg, sid, site, n, start):
    """Jobs of one Eightfold site that wait to be read."""
    with pg.connect() as c:
        for i in range(start, start + n):
            j = c.execute(
                "INSERT INTO jobs (key, company, company_norm, title, title_norm, url, ats, ats_job_id, first_seen_at, last_seen_at, waiting) "
                "VALUES (%s, 'A', 'a', 'Analyst', 'analyst', %s, 'eightfold', %s, now() + make_interval(secs => %s), now(), true) RETURNING id",
                (f"k{i}", f"https://{site}.eightfold.ai/careers/job/{i}?domain={site}.com", str(i), i),
            ).fetchone()  # fmt: skip
            c.execute(
                "INSERT INTO job_sightings (job_id, source_id, url, first_seen_at, last_seen_at) VALUES (%s, %s, '', now(), now())",
                (j["id"], sid),
            )


def test_a_paused_company_does_not_hold_up_the_others_or_the_link_checks(poller, pg, clock):
    sid = add_board(pg, slug="easy:easy.com", ats="eightfold")
    _jobs(pg, sid, "easy", 5, 1)
    _jobs(pg, sid, "strict", 60, 100)  # newer, so they would come first
    poller.limiter.pause("strict.eightfold.ai")
    picked = describe.due(poller.pool, poller.settings, clock.now)
    assert len(picked) == 5 and all("easy.eightfold" in j["url"] for j in picked)
    clock.advance(days=30)
    due = checks.due(poller.pool, poller.settings, clock.now)
    assert len(due) == 5 and all("easy.eightfold" in j["url"] for j in due)


def test_companies_on_the_newer_eightfold_do_not_pause_it_by_being_read(poller, pg, clock):
    def site(request):
        """The old address says no, the new one answers."""
        if "/apply/v2/" in request.url.path:
            return httpx.Response(403)
        return httpx.Response(
            200, json={"data": {"jobDescription": "<p>Analyst in Austin.</p>", "location": "Austin, TX, US"}}
        )

    poller.transport.inner = httpx.MockTransport(site)
    poller.limiter.sleep = lambda s: None
    sid = add_board(pg, slug="new:new.com", ats="eightfold")
    _jobs(pg, sid, "new", 12, 1)
    poller.describe_queue()
    assert float(_row(pg, "eightfold.ai")["paused_for"] or -1) < 0 and _limit(pg, "eightfold.ai")["refusals"] == 0
    with pg.connect() as c:
        assert c.execute("SELECT count(*) AS n FROM job_text").fetchone()["n"] == 12
