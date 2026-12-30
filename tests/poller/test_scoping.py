"""Keeping only U.S. jobs for people starting out: what is never saved, dropped later, held back or let back in."""

from __future__ import annotations

import dataclasses
from datetime import timedelta

import httpx
import pytest
from pollhelp import add_board, add_list, gh, jobs, read
from psycopg import sql

from appa import feeds
from appa.feeds import Detail
from appa.poller import describe, scoping
from appa.tags import scope

US_TEXT = "Reports to the lead. Benefits include a 401(k) match. We are an E-Verify employer."
UK_TEXT = "Salary £28,000 plus 25 days off and bank holidays. You need the right to work in the UK."


@pytest.fixture
def pages(monkeypatch, board):
    """The fake ATS with a page for each posting: `pages[url] = Detail(...)`, or an exception to raise."""
    out: dict[str, Detail | Exception] = {}

    def detail(listing):
        """What the test set for this link."""
        got = out.get(listing.url, httpx.ConnectError("no page"))
        if isinstance(got, Exception):
            raise got
        return got

    monkeypatch.setitem(feeds.BOARDS, "fakeats", dataclasses.replace(board.feed, detail=detail))
    return out


def passed(pg) -> dict[str, dict]:
    """Every posting left out, by key."""
    with pg.connect("poller") as c:
        return {r["key"]: r for r in c.execute("SELECT * FROM passed_over ORDER BY key")}


def judged(monkeypatch) -> list[str]:
    """Titles tagged from here on: a skipped posting must not be tagged at all."""
    seen = []
    real = scoping.tagger.tag
    monkeypatch.setattr(scoping.tagger, "tag", lambda p: seen.append(p.title) or real(p))
    return seen


# ---- before saving ------------------------------------------------------------------------------------------


def test_only_us_jobs_for_people_starting_out_are_saved(poller, pg, board):
    sid = add_board(pg)
    board.jobs["acme"] = [
        gh(1, title="Software Engineer, New Grad"),
        gh(2, title="Senior Software Engineer"),
        gh(3, title="Analyst", location="London, UK"),
        gh(4, title="Analyst", location="Berlin", hints={"country": "Germany"}),
        gh(5, title="Marketing Intern", location="Remote"),  # only says remote: kept
        gh(6, title="Marketing Intern", location="Remote - Canada"),
        gh(7, title="Analyst", location="Plant 4", hints={"country": "US"}),
        gh(8, title="Analyst", location="Plant 5"),  # nothing says where, and this board's pages can't be asked
        gh(9, title="Analyst", location="Toronto, Canada; Austin, TX"),  # one of its places is enough
    ]
    r = read(poller, sid)
    assert (r["seen"], r["new"]) == (9, 4)  # `seen` counts every row, so board sizes stay comparable
    assert set(jobs(pg)) == {f"greenhouse:{n}" for n in (1, 5, 7, 9)}
    assert {k: v["why"] for k, v in passed(pg).items()} == {
        "greenhouse:2": "level", "greenhouse:3": "abroad", "greenhouse:4": "abroad", "greenhouse:6": "abroad",
        "greenhouse:8": "unknown",
    }  # fmt: skip


def test_a_board_whose_other_jobs_are_here_vouches_for_one_that_does_not_say(poller, pg, board):
    here, there = add_board(pg, "here"), add_board(pg, "there")
    board.jobs["here"] = [gh(n, company="Here") for n in range(1, 7)] + [gh(9, company="Here", location="Plant 5")]
    board.jobs["there"] = [gh(n, company="There", location="Leeds, UK") for n in range(11, 17)]
    board.jobs["there"] += [gh(19, company="There", location="Plant 5"), gh(20, company="There", location="Remote")]
    read(poller, here)
    read(poller, there)
    assert "greenhouse:9" in jobs(pg)
    assert not {"greenhouse:19", "greenhouse:20"} & set(jobs(pg))  # its remote job isn't one from here either


def test_a_posting_left_out_is_skipped_until_its_listing_changes(poller, pg, board, clock, monkeypatch):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1, title="Senior Analyst"), gh(2)]
    read(poller, sid)
    first = passed(pg)["greenhouse:1"]
    seen = judged(monkeypatch)
    clock.advance(hours=6)
    read(poller, sid)
    assert "Senior Analyst" not in seen
    assert passed(pg)["greenhouse:1"] == first

    clock.advance(hours=6)
    board.jobs["acme"] = [gh(1, title="Analyst I"), gh(2)]
    read(poller, sid)
    assert "greenhouse:1" in jobs(pg) and passed(pg) == {}


def test_a_job_let_back_in_does_not_look_new(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1, title="Senior Analyst"), gh(2)]
    read(poller, sid)
    began = clock.now
    clock.advance(days=9)
    board.jobs["acme"] = [gh(1, title="Analyst I"), gh(2), gh(3)]
    read(poller, sid)
    got = jobs(pg)
    assert got["greenhouse:1"]["dropped_at"] == began  # when it was first left out
    assert got["greenhouse:3"]["dropped_at"] == clock.now


def test_new_rules_look_at_everything_left_out_again(poller, pg, board, clock, monkeypatch):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1, title="Senior Analyst"), gh(2)]
    read(poller, sid)
    monkeypatch.setattr(scope, "VERSION", scope.VERSION + 1)
    seen = judged(monkeypatch)
    clock.advance(hours=6)
    read(poller, sid)
    assert "Senior Analyst" in seen and passed(pg)["greenhouse:1"]["rules"] == scope.VERSION


def test_the_employers_own_board_overrules_a_list(poller, pg, board, lst, clock):
    b, s = add_board(pg), add_list(pg)
    lst.rows = [gh(1, title="Senior Analyst"), gh(2, title="Senior Analyst")]
    read(poller, s)
    assert set(passed(pg)) == {"greenhouse:1", "greenhouse:2"}
    board.jobs["acme"] = [gh(1, title="Analyst, New Grad"), gh(2, title="Senior Analyst")]
    read(poller, b)
    assert set(jobs(pg)) == {"greenhouse:1"} and passed(pg)["greenhouse:2"]["source_id"] == b
    lst.rows = [gh(2, title="Analyst, New Grad")]  # a list's word doesn't overrule the board's
    clock.advance(hours=6)
    read(poller, s)
    assert set(jobs(pg)) == {"greenhouse:1"}


def test_left_out_postings_nobody_lists_any_more_are_forgotten(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1, title="Senior Analyst"), gh(2, title="Senior Nurse"), gh(3)]
    read(poller, sid)
    for _ in range(4):
        clock.advance(days=9)
        board.jobs["acme"] = [gh(1, title="Senior Analyst"), gh(3)]
        read(poller, sid)
    poller.check_links()
    assert set(passed(pg)) == {"greenhouse:1"}


# ---- after saving -------------------------------------------------------------------------------------------


def test_a_saved_job_is_dropped_when_its_listing_turns_senior(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1, title="Analyst"), gh(2)]
    read(poller, sid)
    clock.advance(hours=6)
    board.jobs["acme"] = [gh(1, title="Principal Analyst"), gh(2)]
    read(poller, sid)
    assert set(jobs(pg)) == {"greenhouse:2"} and passed(pg)["greenhouse:1"]["why"] == "level"


def test_a_saved_job_is_dropped_when_its_text_asks_for_years(poller, pg, board):
    sid = add_board(pg)
    x = gh(1, title="Analyst")
    board.jobs["acme"] = [x]
    read(poller, sid)
    board.texts[x.url] = "You bring 8+ years of professional experience in analytics."
    assert poller.describe_queue() == 1
    assert jobs(pg) == {} and passed(pg)["greenhouse:1"]["why"] == "level"
    with pg.connect("poller") as c:  # nothing of it is left behind
        for table in ("job_text", "job_sightings", "job_evidence"):
            assert c.execute(sql.SQL("SELECT count(*) AS n FROM {}").format(sql.Identifier(table))).fetchone()["n"] == 0


def test_an_unclear_job_is_hidden_until_its_page_says_where_it_is(poller, pg, board, pages):
    sid = add_board(pg)
    here, there, both = gh(1, location="2 Locations"), gh(2, location="Main Hospital"), gh(3, location="2 Locations")
    board.jobs["acme"] = [here, there, both]
    read(poller, sid)
    assert {j["country_check"] for j in jobs(pg).values()} == {"hold"}
    assert not any(j["public"] for j in jobs(pg).values())

    pages[here.url] = Detail("Help out.", {"country": "US"}, "Austin, TX; Dallas, TX")
    pages[there.url] = Detail("Help out.", {"country": "Canada"})
    pages[both.url] = Detail("Help out.", {"country": "GB"}, "London, UK; Boston, MA")
    assert poller.describe_queue() == 3
    got = jobs(pg)
    assert set(got) == {"greenhouse:1", "greenhouse:3"} and passed(pg)["greenhouse:2"]["why"] == "abroad"
    assert all(j["public"] and j["country_check"] == "ok" for j in got.values())
    assert got["greenhouse:1"]["location"] == "Austin, TX; Dallas, TX"  # instead of a count
    assert {"US-TX/Austin", "US-TX/Dallas"} <= set(got["greenhouse:1"]["places"])


def test_a_page_that_names_only_its_first_country_does_not_hide_the_us_one_the_board_gave(poller, pg, board, pages):
    sid = add_board(pg)
    x = gh(1, location="2 Locations", hints={"country": "United States"})
    board.jobs["acme"] = [x]
    pages[x.url] = Detail("Help out.", {"country": "Switzerland"})
    read(poller, sid)
    poller.describe_queue()
    assert jobs(pg)["greenhouse:1"]["public"]


def test_the_places_a_page_named_stay_when_the_list_only_counts_them(poller, pg, board, pages, clock):
    sid = add_board(pg)
    x = gh(1, location="2 Locations")
    board.jobs["acme"] = [x]
    pages[x.url] = Detail("Help out.", {"country": "US"}, "Austin, TX; Dallas, TX")
    read(poller, sid)
    poller.describe_queue()
    clock.advance(hours=6)
    read(poller, sid)
    assert jobs(pg)["greenhouse:1"]["location"] == "Austin, TX; Dallas, TX"


def test_a_job_that_looks_like_the_us_is_hidden_too_until_its_page_is_asked(poller, pg, board, pages):
    sid = add_board(pg)
    x, y = gh(1, location="Main Hospital", description=US_TEXT), gh(2, location="Main Hospital", description=UK_TEXT)
    board.jobs["acme"] = [x, y]
    read(poller, sid)
    got = jobs(pg)
    assert (got["greenhouse:1"]["country_check"], got["greenhouse:1"]["public"]) == ("ask", False)
    assert (got["greenhouse:2"]["country_check"], got["greenhouse:2"]["public"]) == ("hold", False)
    pages[x.url] = Detail(US_TEXT, {"country": "US"})
    assert poller.describe_queue() == 1  # its text is saved, and its page is asked all the same
    assert jobs(pg)["greenhouse:1"]["country_check"] == "ok" and jobs(pg)["greenhouse:1"]["public"]


def test_pages_of_jobs_that_only_wait_for_that_are_asked_first(poller, pg, board, pages):
    """Jobs that may not be shown whatever their page says are asked last, even new-grad jobs and unclear places."""
    secret, acme = add_board(pg, "secret", public_use="forbidden"), add_board(pg)
    inside = "https://acme.wd5.myworkdayjobs.com/InternalCareers/job/NYC/Analyst_R1"
    relisted = "https://www.linkedin.com/jobs/view/987654"
    board.jobs["acme"] = [
        gh(1, title="Analyst"),
        gh(2, title="Analyst", location="Main Hospital"),
        gh(3, title="Analyst", location="Main Hospital", description=US_TEXT),
        gh(4, title="Analyst, New Grad").model_copy(update={"url": inside, "ats_job_id": "R1"}),
        gh(5, title="Analyst, New Grad").model_copy(update={"url": relisted, "ats_job_id": "987654"}),
    ]
    board.jobs["secret"] = [
        gh(6, title="Analyst, New Grad"),
        gh(7, title="Analyst, New Grad", location="Main Hospital"),
    ]
    read(poller, acme)
    read(poller, secret)
    order = [j["url"] for j in describe.due(poller.pool, poller.settings, poller.clock())]
    assert len(order) == 7
    assert {u.split("/")[-1] for u in order[:3]} == {"1", "2", "3"}


def test_a_page_that_never_answers_leaves_the_job_to_the_other_signs(poller, pg, board, pages, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [
        gh(1, location="Main Hospital", description=US_TEXT), gh(2, location="Main Hospital", description="Help."),
        gh(3),
    ]  # fmt: skip
    read(poller, sid)
    for _ in range(poller.settings.describe_tries):
        assert poller.describe_queue() == 0
        clock.advance(days=2)
    got = jobs(pg)
    assert set(got) == {"greenhouse:1", "greenhouse:3"} and got["greenhouse:1"]["country_check"] == "ok"
    assert got["greenhouse:1"]["public"] and not got["greenhouse:3"]["public"]  # the third has no text to show
    assert passed(pg)["greenhouse:2"]["why"] == "unknown"


def test_a_page_with_no_country_is_not_asked_forever(poller, pg, board, pages, clock):
    sid = add_board(pg)
    x = gh(1, location="Main Hospital")
    board.jobs["acme"] = [x]
    pages[x.url] = Detail("Help out at the front desk.")
    read(poller, sid)
    assert poller.describe_queue() == 1
    assert jobs(pg) == {} and passed(pg)["greenhouse:1"]["why"] == "unknown"


# ---- jobs saved before this rule ----------------------------------------------------------------------------


def _older(pg, **levels: list[str]) -> None:
    """Make saved jobs look as older rules left them: tagged earlier, with these levels."""
    with pg.connect("poller") as c:
        c.execute("UPDATE jobs SET tags_version = 1")
        for n, lv in levels.items():
            c.execute("UPDATE jobs SET levels = %s WHERE key = %s", (lv, f"greenhouse:{n[1:]}"))


def test_old_mid_and_senior_jobs_are_dropped_first(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(n) for n in range(1, 5)]
    read(poller, sid)
    _older(pg, j1=["senior"], j2=["mid", "senior"], j3=["entry", "mid"], j4=["unconfirmed"])
    clock.advance(hours=1)
    assert poller.work_queues() == 2
    assert set(jobs(pg)) == {"greenhouse:3", "greenhouse:4"}
    assert {k: v["why"] for k, v in passed(pg).items()} == {"greenhouse:1": "level", "greenhouse:2": "level"}
    assert poller.drop_senior() == 0


def test_the_next_read_does_not_bring_dropped_jobs_back(poller, pg, board, clock, monkeypatch):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1, title="Senior Analyst"), gh(2)]
    with monkeypatch.context() as before_the_rule:
        before_the_rule.setattr(scope, "LEVELS", (*scope.LEVELS, "senior"))
        read(poller, sid)
    assert len(jobs(pg)) == 2
    _older(pg, j1=["senior"])
    poller.drop_senior()
    clock.advance(hours=6)
    assert read(poller, sid)["new"] == 0
    assert set(jobs(pg)) == {"greenhouse:2"}


def test_tagging_old_jobs_again_drops_the_ones_abroad(poller, pg, board):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1), gh(2)]
    read(poller, sid)
    with pg.connect("poller") as c:
        c.execute("UPDATE jobs SET location = 'London, UK' WHERE key = 'greenhouse:1'")
    _older(pg)
    assert poller.retag() == 2
    assert set(jobs(pg)) == {"greenhouse:2"} and passed(pg)["greenhouse:1"]["why"] == "abroad"


def test_a_job_dropped_before_its_board_was_read_again_gets_a_second_look(poller, pg, board, clock, monkeypatch):
    """The first hours after these rules arrive: a saved job is judged with less than its board now says."""
    sid = add_board(pg)
    here = gh(9, title="Network Engineer", location="Hybrid", hints={"country": "United States"})
    away = gh(8, title="Network Engineer", location="Hybrid", hints={"country": "Canada"})
    board.jobs["acme"] = [here, away]
    with monkeypatch.context() as before_the_rule:
        before_the_rule.setattr(scoping.scope, "where", lambda *a: scope.Where("us", "source"))
        read(poller, sid)
    with pg.connect("poller") as c:  # as the migration leaves them
        c.execute("UPDATE job_sightings SET digest = '', hints = hints - 'country'")
        c.execute("UPDATE sources SET us_jobs = 0, abroad_jobs = 0")
    _older(pg)
    assert poller.retag() == 2 and jobs(pg) == {}
    clock.advance(hours=6)
    read(poller, sid)
    assert set(jobs(pg)) == {"greenhouse:9"} and passed(pg)["greenhouse:8"]["digest"]
    seen = judged(monkeypatch)
    clock.advance(hours=6)
    read(poller, sid)
    assert seen == []  # the one abroad is settled now


def test_a_page_with_a_country_but_no_text_is_not_asked_forever(poller, pg, board, pages, clock):
    sid = add_board(pg)
    x = gh(1, location="2 Locations", description="")
    board.jobs["acme"] = [x]
    pages[x.url] = Detail("", {"country": "US"})
    read(poller, sid)
    asked = 0
    for _ in range(12):
        asked += poller.describe_queue()
        clock.advance(hours=1)
    assert asked == poller.settings.describe_tries
    assert not jobs(pg)["greenhouse:1"]["public"]


def test_odd_characters_stop_neither_a_board_nor_a_page(poller, pg, board, pages, clock):
    sid = add_board(pg)
    unclear = gh(3, title="Clerk", location="2 Locations")
    board.jobs["acme"] = [
        gh(1, title="Analyst\x00 I", description=f"{US_TEXT}\x00"),
        gh(2, title="Cook", description="Cook lunch."),
        unclear,
    ]
    pages[unclear.url] = Detail(text=f"A small team.\x00 {US_TEXT} \udc00")
    assert read(poller, sid)["ok"]
    for _ in range(4):
        poller.work_queues()
        clock.advance(hours=1)
    assert {j["title"] for j in jobs(pg).values() if j["public"]} == {"Analyst I", "Cook", "Clerk"}


def test_dropping_a_job_leaves_its_repost(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1, title="Analyst"), gh(9)]
    read(poller, sid)
    with pg.connect("poller") as c:
        c.execute("UPDATE jobs SET closed_at = %s WHERE key = 'greenhouse:1'", (clock.now,))
    clock.advance(days=2)
    board.jobs["acme"] = [gh(2, title="Analyst"), gh(9)]
    read(poller, sid)
    assert jobs(pg)["greenhouse:2"]["repost_of"] == jobs(pg)["greenhouse:1"]["id"]
    _older(pg, j1=["senior"])
    poller.drop_senior()
    assert jobs(pg)["greenhouse:2"]["repost_of"] is None


def test_a_place_rule_that_breaks_keeps_the_job(poller, pg, board, monkeypatch):
    sid = add_board(pg)
    monkeypatch.setattr(scoping.scope, "where", lambda *a: 1 / 0)
    board.jobs["acme"] = [gh(1, location="London, UK")]
    read(poller, sid)
    assert set(jobs(pg)) == {"greenhouse:1"}


def test_the_age_of_a_left_out_posting_moves_about_weekly(poller, pg, board, clock):
    sid = add_board(pg)
    board.jobs["acme"] = [gh(1, title="Senior Analyst"), gh(2)]
    read(poller, sid)
    first = passed(pg)["greenhouse:1"]["seen_at"]
    clock.advance(days=3)
    read(poller, sid)
    assert passed(pg)["greenhouse:1"]["seen_at"] == first
    clock.advance(days=5)
    read(poller, sid)
    assert passed(pg)["greenhouse:1"]["seen_at"] == first + timedelta(days=8)
