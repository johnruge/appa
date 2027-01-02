"""Saving reads: when a job dropped, reposts, closing and reopening, low-count reads."""

from datetime import UTC, date, datetime, time, timedelta

import httpx
from pollhelp import add_board, add_list, gh, jobs, read

from appa.feeds import Listing
from appa.sources import http


def test_first_read_is_a_backfill_and_later_jobs_are_new(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1), gh(2)]
    r = read(poller, sid)
    assert (r["seen"], r["new"], r["closed"]) == (2, 2, 0)
    assert all(j["dropped_at"] is None for j in jobs(pg).values())  # no posted date: undated, never "new"

    clock.advance(hours=6)
    board.jobs["acme"] = [gh(1), gh(2), gh(3)]
    read(poller, sid)
    got = jobs(pg)
    assert got["greenhouse:3"]["dropped_at"] == clock.now == got["greenhouse:3"]["first_seen_at"]
    assert got["greenhouse:1"]["dropped_at"] is None  # set once, never changed


def test_a_backfill_takes_the_boards_own_posted_date(poller, pg, board, clock):
    sid = add_board(pg)
    today = clock.now.date()
    board.jobs["acme"] = [gh(1, posted_at=today - timedelta(days=60)), gh(2)]
    read(poller, sid)
    got = jobs(pg)
    sixty = datetime.combine(today - timedelta(days=60), time(12), tzinfo=UTC)
    assert got["greenhouse:1"]["dropped_at"] == sixty == got["greenhouse:1"]["posted_at"]
    assert got["greenhouse:2"]["dropped_at"] is None


def test_jobs_posted_more_than_90_days_ago_are_never_saved(poller, pg, board, clock):
    sid = add_board(pg)
    today = clock.now.date()
    board.jobs["acme"] = [
        gh(1, posted_at=today - timedelta(days=89)),
        gh(2, posted_at=today - timedelta(days=120)),  # still open, but too old for the board
        gh(3),  # no date: kept
    ]
    r = read(poller, sid)
    assert (r["seen"], r["new"]) == (3, 2)  # seen counts every listed row, so board sizes stay comparable
    assert set(jobs(pg)) == {"greenhouse:1", "greenhouse:3"}


def test_a_job_that_ages_past_90_days_stops_being_seen_and_closes(poller, pg, board, clock):
    sid = add_board(pg)
    posted = clock.now.date() - timedelta(days=80)
    board.jobs["acme"] = [gh(1, posted_at=posted), gh(2)]
    read(poller, sid)
    assert jobs(pg)["greenhouse:1"]["closed_at"] is None
    for _ in range(4):  # from day 15 it is past 90 days; it then misses two complete reads a day apart
        clock.advance(days=5)
        read(poller, sid)
    got = jobs(pg)
    assert got["greenhouse:1"]["closed_at"] is not None
    assert got["greenhouse:2"]["closed_at"] is None


def test_dropped_uses_the_ats_date_only_within_three_days(poller, pg, board, clock):
    sid = add_board(pg)
    read(poller, sid)  # empty backfill
    today = clock.now.date()
    board.jobs["acme"] = [
        gh(1, posted_at=today - timedelta(days=1)),
        gh(2, posted_at=today - timedelta(days=10)),
        gh(3, posted_at=today + timedelta(days=2)),  # a future date is clamped to first seen
    ]
    clock.advance(hours=6)
    read(poller, sid)
    got = jobs(pg)
    yesterday = datetime.combine(today - timedelta(days=1), time(12), tzinfo=UTC)
    assert got["greenhouse:1"]["dropped_at"] == yesterday == got["greenhouse:1"]["posted_at"]
    assert got["greenhouse:2"]["dropped_at"] == clock.now  # too old to trust: first seen
    assert got["greenhouse:2"]["posted_at"] < clock.now
    assert got["greenhouse:3"]["posted_at"] == clock.now == got["greenhouse:3"]["dropped_at"]


def test_list_dates_never_count(poller, pg, lst, clock):
    sid = add_list(pg)
    read(poller, sid)
    lst.rows = [gh(1, posted_at=clock.now.date() - timedelta(days=1))]
    clock.advance(hours=3)
    read(poller, sid)
    j = jobs(pg)["greenhouse:1"]
    assert j["posted_at"] is None and j["dropped_at"] == clock.now


def test_first_read_after_a_day_of_failures_is_a_backfill(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1)]
    read(poller, sid)
    for _ in range(3):
        clock.advance(hours=10)
        board.jobs["acme"] = httpx.ConnectError("down")
        assert read(poller, sid)["error"] == "network"
    clock.advance(hours=1)
    board.jobs["acme"] = [gh(1), gh(2)]
    read(poller, sid)
    assert jobs(pg)["greenhouse:2"]["dropped_at"] is None  # we can't tell when it appeared


def test_short_failure_does_not_make_a_backfill(poller, pg, board, clock):
    sid = add_board(pg)
    read(poller, sid)
    clock.advance(hours=2)
    board.jobs["acme"] = httpx.ConnectError("down")
    read(poller, sid)
    clock.advance(hours=2)
    board.jobs["acme"] = [gh(5)]
    read(poller, sid)
    assert jobs(pg)["greenhouse:5"]["dropped_at"] == clock.now


def _close(poller, pg, board, clock, sid, keep):
    """Two complete reads 24 h apart without the other jobs."""
    for hours in (6, 24):
        clock.advance(hours=hours)
        board.jobs["acme"] = keep
        read(poller, sid)


def test_a_job_missing_from_two_complete_reads_a_day_apart_closes(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1), gh(2), gh(3)]
    read(poller, sid)
    clock.advance(hours=6)
    board.jobs["acme"] = [gh(1), gh(2)]
    read(poller, sid)
    j = jobs(pg)["greenhouse:3"]
    assert j["closed_at"] is None and j["missing_reads"] == 1
    clock.advance(hours=6)  # a second miss, but under 24 h after the first
    read(poller, sid)
    assert jobs(pg)["greenhouse:3"]["closed_at"] is None
    clock.advance(hours=18)
    r = read(poller, sid)
    assert r["closed"] == 1
    assert jobs(pg)["greenhouse:3"]["closed_at"] == clock.now
    with pg.connect() as c:  # kept as a record, never deleted
        assert c.execute("SELECT count(*) AS n FROM jobs").fetchone()["n"] == 3


def test_a_closed_job_seen_again_reopens(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1), gh(2), gh(3)]
    read(poller, sid)
    _close(poller, pg, board, clock, sid, [gh(1), gh(2)])
    assert jobs(pg)["greenhouse:3"]["closed_at"] is not None
    clock.advance(hours=6)
    board.jobs["acme"] = [gh(1), gh(2), gh(3)]
    read(poller, sid)
    j = jobs(pg)["greenhouse:3"]
    assert j["closed_at"] is None and j["missing_reads"] == 0 and j["missing_since"] is None


def test_seen_again_before_closing_resets_missing(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1), gh(2)]
    read(poller, sid)
    clock.advance(hours=6)
    board.jobs["acme"] = [gh(1)]
    read(poller, sid)
    clock.advance(hours=6)
    board.jobs["acme"] = [gh(1), gh(2)]
    read(poller, sid)
    clock.advance(hours=30)
    board.jobs["acme"] = [gh(1)]
    read(poller, sid)
    assert jobs(pg)["greenhouse:2"]["closed_at"] is None  # only one miss since it came back


def test_low_count_reads_close_nothing_until_the_third(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(i) for i in range(10)]
    read(poller, sid)
    for _ in range(2):
        clock.advance(hours=25)
        board.jobs["acme"] = [gh(0), gh(1)]
        r = read(poller, sid)
        assert r["low"] and r["closed"] == 0
        assert all(j["missing_reads"] == 0 for j in jobs(pg).values())
    clock.advance(hours=25)
    r = read(poller, sid)  # the third low read in a row: the board really shrank
    assert not r["low"]
    with pg.connect() as c:
        src = c.execute("SELECT last_count, low_reads FROM sources WHERE id = %s", (sid,)).fetchone()
    assert src == {"last_count": 2, "low_reads": 0}
    clock.advance(hours=25)
    r = read(poller, sid)
    assert r["closed"] == 8


def test_a_read_cut_short_by_an_http_error_closes_nothing(poller, pg, board, clock, web):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1), gh(2)]
    read(poller, sid)
    web.routes["https://fake.example/page2"] = 500

    def partial():
        """Page 1 works; page 2 fails and the feed keeps what it has (as some feeds do)."""
        try:
            http.get_json("https://fake.example/page2")
        except httpx.HTTPStatusError:
            pass
        return [gh(1)]

    for hours in (6, 24, 24):
        clock.advance(hours=hours)
        board.jobs["acme"] = partial
        read(poller, sid)
    assert jobs(pg)["greenhouse:2"]["closed_at"] is None


def test_a_job_on_another_complete_board_stays_open(poller, pg, board, clock):
    a, b = add_board(pg, "acme"), add_board(pg, "acme2")
    board.jobs["acme"] = board.jobs["acme2"] = [gh(1), gh(2)]
    read(poller, a)
    read(poller, b)
    for hours in (6, 24):
        clock.advance(hours=hours)
        board.jobs["acme"] = [gh(1)]
        read(poller, a)
        read(poller, b)
    assert jobs(pg)["greenhouse:2"]["closed_at"] is None


def test_lists_never_close_jobs(poller, pg, lst, clock):
    sid = add_list(pg)
    lst.rows = [gh(1), gh(2)]
    read(poller, sid)
    for hours in (6, 24, 24):
        clock.advance(hours=hours)
        lst.rows = [gh(1)]
        read(poller, sid)
    assert jobs(pg)["greenhouse:2"]["closed_at"] is None


def test_a_new_job_like_one_closed_this_month_is_a_repost(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1, title="Data Analyst"), gh(2)]
    read(poller, sid)
    _close(poller, pg, board, clock, sid, [gh(2)])
    old = jobs(pg)["greenhouse:1"]
    assert old["closed_at"] is not None
    clock.advance(days=3)
    board.jobs["acme"] = [gh(2), gh(9, title="Data  Analyst"), gh(10, title="Data Analyst", location="Remote")]
    read(poller, sid)
    got = jobs(pg)
    assert got["greenhouse:9"]["repost_of"] == old["id"]
    assert got["greenhouse:10"]["repost_of"] is None  # another place is another job


def test_an_old_close_is_not_a_repost(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1, title="Data Analyst"), gh(2)]
    read(poller, sid)
    _close(poller, pg, board, clock, sid, [gh(2)])
    clock.advance(days=31)
    board.jobs["acme"] = [gh(2), gh(9, title="Data Analyst")]
    read(poller, sid)
    assert jobs(pg)["greenhouse:9"]["repost_of"] is None


def test_sightings_hints_and_normalized_names(poller, pg, board, lst):
    b, s = add_board(pg), add_list(pg)
    board.jobs["acme"] = [gh(1, company="Acme, Inc.", title="C++ Engineer")]
    lst.rows = [gh(1, company="Acme, Inc.", title="C++ Engineer", hints={"level": "entry"})]
    read(poller, b)
    read(poller, s)
    j = jobs(pg)["greenhouse:1"]
    assert j["title_norm"] == "c++ engineer" and j["company_norm"] == "acme"
    with pg.connect() as c:
        rows = c.execute("SELECT source_id, hints FROM job_sightings ORDER BY source_id").fetchall()
    assert [r["source_id"] for r in rows] == [b, s] and rows[1]["hints"] == {"level": "entry"}


def test_posted_at_is_never_after_first_seen(poller, pg, board, lst, clock):
    s = add_list(pg)
    lst.rows = [gh(1)]
    read(poller, s)
    first = jobs(pg)["greenhouse:1"]["first_seen_at"]
    b = add_board(pg)
    clock.advance(days=2)
    board.jobs["acme"] = [gh(1, posted_at=date.today() + timedelta(days=5))]
    read(poller, b)
    assert jobs(pg)["greenhouse:1"]["posted_at"] == first


def _partial(*keep):
    """A read that loses a page to a 500 and returns what it has (as some feeds do)."""

    def call():
        """Page 2 fails; keep page 1."""
        try:
            http.get_json("https://fake.example/page2")
        except httpx.HTTPStatusError:
            pass
        return list(keep)

    return call


def test_low_reads_cut_short_never_become_the_new_normal(poller, pg, board, clock, web):
    web.routes["https://fake.example/page2"] = 500
    sid = add_board(pg)
    board.jobs["acme"] = [gh(i) for i in range(10)]
    read(poller, sid)
    for _ in range(3):  # three reads cut short by errors: they say nothing about the board's size
        clock.advance(hours=25)
        board.jobs["acme"] = _partial(gh(0), gh(1))
        assert read(poller, sid)["low"]
    with pg.connect() as c:
        src = c.execute("SELECT last_count, low_reads FROM sources WHERE id = %s", (sid,)).fetchone()
    assert src == {"last_count": 10, "low_reads": 0}
    for _ in range(2):  # the first two complete low reads still close nothing
        clock.advance(hours=25)
        board.jobs["acme"] = [gh(0), gh(1)]
        r = read(poller, sid)
        assert r["low"] and r["closed"] == 0
    assert all(j["closed_at"] is None for j in jobs(pg).values())


def test_reads_refused_by_a_paused_host_for_a_day_make_a_backfill(poller, pg, board, clock):
    from appa.poller import limits

    sid = add_board(pg)
    board.jobs["acme"] = [gh(1)]
    read(poller, sid)
    for _ in range(3):
        clock.advance(hours=10)
        board.jobs["acme"] = limits.HostPaused("paused")
        assert read(poller, sid)["error"] == "paused"
    clock.advance(hours=1)
    board.jobs["acme"] = [gh(1), gh(2)]
    read(poller, sid)
    assert jobs(pg)["greenhouse:2"]["dropped_at"] is None  # we can't tell when it appeared


def test_a_read_near_its_feeds_page_cap_closes_nothing(poller, pg, board, clock, monkeypatch):
    from appa.poller import config

    monkeypatch.setitem(config.READ_CAPS, "fakeats", 10)
    sid = add_board(pg)
    board.jobs["acme"] = [gh(i) for i in range(9)]  # 9 of a 10-row cap: the feed may have stopped early
    read(poller, sid)
    for hours in (6, 24, 24):
        clock.advance(hours=hours)
        board.jobs["acme"] = [gh(i) for i in range(1, 10)]
        read(poller, sid)
    assert jobs(pg)["greenhouse:0"]["closed_at"] is None


def test_read_caps_match_the_feeds_page_limits():
    import importlib

    from appa.poller.config import READ_CAPS

    for ats, cap in READ_CAPS.items():
        mod = importlib.import_module(f"appa.feeds.boards.{ats.removesuffix('_eu')}")
        page = getattr(mod, "PAGE_SIZE", None) or mod.PAGE
        assert cap == page * mod.MAX_PAGES, ats


def test_a_workday_read_that_stopped_early_closes_nothing(poller, pg, clock, monkeypatch):
    from appa import feeds
    from appa.feeds.boards import workday

    feeds.load_all()
    got = {"listings": [gh(1), gh(2)], "complete": True}
    monkeypatch.setattr(workday, "read", lambda slug, opts=None, seen=(), out=None: workday.Read(**got))
    sid = add_board(pg, "acme:wd1:External", ats="workday")
    read(poller, sid)
    got.update(listings=[gh(1)], complete=False)  # e.g. Workday repeated a page and paging gave up
    for hours in (6, 24, 24):
        clock.advance(hours=hours)
        read(poller, sid)
    assert jobs(pg)["greenhouse:2"]["closed_at"] is None
    got["complete"] = True
    for hours in (6, 24):
        clock.advance(hours=hours)
        read(poller, sid)
    assert jobs(pg)["greenhouse:2"]["closed_at"] == clock.now


def test_a_crash_while_finishing_a_read_leaves_nothing_half_saved(poller, pg, board, monkeypatch):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1)]
    record = poller._record

    def crash(conn, source, started, finished, ok, run, error):
        """Fail the success record, as a crash or a dropped connection would."""
        if ok:
            raise RuntimeError("connection lost")
        record(conn, source, started, finished, ok, run, error)

    monkeypatch.setattr(poller, "_record", crash)
    assert read(poller, sid)["ok"] is False
    assert jobs(pg) == {}
    with pg.connect() as c:
        src = c.execute("SELECT backfilled, last_ok_at, last_count FROM sources WHERE id = %s", (sid,)).fetchone()
    assert src == {"backfilled": False, "last_ok_at": None, "last_count": None}  # the next read is still a backfill


def test_an_unread_job_takes_the_new_link_its_board_gives(poller, pg, board, clock):
    """Its page may never have opened at the old one: it gets the new link and a new round of tries."""
    first, second = add_board(pg), add_board(pg, slug="acme2")
    old = gh(1)
    new = Listing(**{**old.model_dump(), "url": "https://boards.greenhouse.io/acme/jobs/1"})
    assert new.key == old.key and new.url != old.url
    board.jobs["acme"] = board.jobs["acme2"] = [old]
    read(poller, first)
    read(poller, second)

    def tried(**more):
        with pg.connect("poller") as c:
            c.execute("UPDATE jobs SET describe_tries = 4, describe_after = now() + interval '7 days'")
            if more:
                c.execute("UPDATE jobs SET has_text = true")

    tried()
    read(poller, first)  # the same link: still waiting its turn
    assert jobs(pg)[old.key]["describe_tries"] == 4
    board.jobs["acme"] = [new]
    read(poller, first)
    job = jobs(pg)[old.key]
    assert (job["url"], job["describe_tries"], job["describe_after"]) == (new.url, 0, None)

    tried()
    read(poller, second)  # another board that still gives the old link doesn't change it back
    read(poller, first)
    job = jobs(pg)[old.key]
    assert (job["url"], job["describe_tries"]) == (new.url, 4)

    other = Listing(**{**old.model_dump(), "url": "https://boards.greenhouse.io/acme2/jobs/1"})
    assert other.key == old.key
    board.jobs["acme2"] = [other]
    read(poller, second)  # nor does its own new link replace one that another board gave
    assert jobs(pg)[old.key]["url"] == new.url

    tried(read=True)
    board.jobs["acme"] = [old]
    read(poller, first)  # its page opened at the link it has: keep that one
    job = jobs(pg)[old.key]
    assert (job["url"], job["describe_tries"]) == (new.url, 4)
