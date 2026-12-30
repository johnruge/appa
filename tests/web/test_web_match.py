"""POST /api/match: résumés are matched, checked, and never kept."""

import json
import logging

import numpy as np
import psycopg
import pytest
from psycopg import sql
from webseed import MARKER

from appa.match import board as b
from appa.web import matching

RESUME = "Wrote CUDA kernels in C++. Served language models with vLLM. SECRET-RESUME-LINE"
TEXTS = {
    "swe": ("Software Engineer I", "CUDA kernels, vLLM and inference in C++."),
    "ng": ("New Grad Data Analyst", "Dashboards in Tableau and SQL."),
    "closed": ("Backend Engineer", "CUDA kernels and vLLM too."),
    "private": ("Secret Software Engineer", "CUDA kernels and vLLM as well."),
    "fill0": ("Software Engineer", "Web pages in React."),
}


def _write(pg, ids):
    """Match rows for TEXTS, as the poller would write them."""
    with pg.connect() as c:
        for name, (title, text) in TEXTS.items():
            r, _ = b.job_row(ids[name], "Acme", title, [], text)
            c.execute(
                "INSERT INTO job_match (job_id, kin, terms, counts, reads, source, version, changed_at) "
                "VALUES (%s, %s, %s, %s, '', '', 1, now())", (r.job_id, r.kin, r.terms, r.counts))  # fmt: skip
        c.commit()


@pytest.fixture
def match(site, monkeypatch):
    """Ask the seeded site for matches; .site is its client."""
    _write(site.pg, site.ids)
    keeper = matching.Keeper()
    keeper.refresh()
    keeper.ready = True  # these are fewer rows than it waits for
    monkeypatch.setattr(matching, "keeper", keeper)
    monkeypatch.setattr(matching, "_people", matching._Recent(64))
    monkeypatch.setattr(matching, "_lists", matching._Recent(64))

    def ask(resume=RESUME, want="", query="", **kw):
        return site.post(f"/api/match{query}", json={"resume": resume, "want": want}, **kw)

    ask.site, ask.keeper = site, keeper
    return ask


def test_the_best_job_comes_first_and_says_why(match):
    r = match()
    assert r.status_code == 200
    got = r.json()
    first = got["jobs"][0]
    assert first["id"] == match.site.ids["swe"] and "vLLM" in first["why"] and first["copies"] == 0
    assert got["total_estimate"] == len(got["jobs"]) and got["reading"]["q"] == ""
    assert first["title"] == "Software Engineer I" and first["url"].startswith("https://")


def test_closed_and_hidden_jobs_never_match(match):
    ids = {j["id"] for j in match().json()["jobs"]}
    assert not ids & {match.site.ids["closed"], match.site.ids["private"]}


def test_a_job_that_closes_leaves_at_once(match):
    assert match().json()["jobs"][0]["id"] == match.site.ids["swe"]
    with match.site.pg.connect() as c:
        c.execute("UPDATE jobs SET closed_at = now() WHERE id = %s", (match.site.ids["swe"],))
        c.commit()
    assert match.site.ids["swe"] not in {j["id"] for j in match().json()["jobs"]}


def test_filters_and_pages_apply(match):
    both = "CUDA vLLM Tableau SQL"
    assert {j["id"] for j in match(both).json()["jobs"]} == {match.site.ids["swe"], match.site.ids["ng"]}
    assert [j["id"] for j in match(both, query="?level=new_grad").json()["jobs"]] == [match.site.ids["ng"]]
    one, two = (match(both, query=f"?limit=1&page={n}").json() for n in (1, 2))
    assert len(one["jobs"]) == len(two["jobs"]) == 1 and one["jobs"] != two["jobs"] and one["total_estimate"] == 2
    assert match(both, query="?limit=1&page=3").json()["jobs"] == []
    assert match(query="?colour=red").status_code == 400
    assert match(query="?cursor=abc").status_code == 400


def test_what_someone_wants_is_enough(match):
    assert match("", "data analyst").json()["jobs"][0]["id"] == match.site.ids["ng"]


@pytest.mark.parametrize("sent", [
    b"", b"[]", b"nope", b'{"resume": 5}', b'{"resume": ""}', b'{"resume": "the and of"}', b'{"resume": "x", "file": "y"}',
    json.dumps({"resume": "a" * 12_001}).encode(), json.dumps({"resume": "CUDA", "want": "a" * 201}).encode(),
    b"[" * 5000,
])  # fmt: skip
def test_a_bad_body_is_a_400_that_says_what_to_fix(match, sent):
    r = match.site.post("/api/match", content=sent, headers={"Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request"
    assert "Traceback" not in r.text


def test_a_long_body_and_another_type_are_refused(match):
    big = match.site.post("/api/match", content=b"x" * 20_000, headers={"Content-Type": "application/json"})
    assert big.status_code == 413
    for kind in ("text/plain", "multipart/form-data; boundary=x", "application/x-www-form-urlencoded"):
        assert match.site.post("/api/match", content=b"{}", headers={"Content-Type": kind}).status_code == 415


def test_only_post_is_answered(match):
    r = match.site.get("/api/match")
    assert r.status_code == 405 and r.headers["allow"] == "POST"


def test_it_has_its_own_limit(match):
    codes = [match().status_code for _ in range(22)]
    assert codes[:20] == [200] * 20 and codes[-1] == 429


def test_half_an_emoji_does_no_harm(match):
    sent = b'{"resume": "CUDA vLLM \\ud83d", "want": "\\udc00 engineer"}'  # a text cut in the middle of one
    r = match.site.post("/api/match", content=sent, headers={"Content-Type": "application/json"})
    assert r.status_code == 200 and r.json()["jobs"][0]["id"] == match.site.ids["swe"]


def test_nothing_of_the_resume_is_kept_or_logged(match, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    r = match(want="SECRET-WISH engineer")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "SECRET-RESUME" not in caplog.text and "SECRET-WISH" not in caplog.text
    assert MARKER not in r.text
    held = [value for cache in (matching._people, matching._lists) for _, value in cache._kept.values()]
    assert len(held) == 2 and "vLLM" in repr(held) and "language models with" not in repr(held)  # words, not the text...
    later = matching.time.monotonic() + matching.RECENT + 1
    monkeypatch.setattr(matching.time, "monotonic", lambda: later)
    matching.forget_old()  # ...and those go by themselves
    assert not matching._people._kept and not matching._lists._kept
    with match.site.pg.connect() as c:
        find = sql.SQL("SELECT count(*) AS n FROM {} x WHERE x::text LIKE '%SECRET-%'")
        for t in ("jobs", "job_match", "job_text", "title_words"):
            assert c.execute(find.format(sql.Identifier(t))).fetchone()["n"] == 0


def test_new_changed_and_deleted_rows_are_picked_up(match, monkeypatch):
    _, ids = match.keeper, match.site.ids
    r, _ = b.job_row(ids["fill1"], "Acme", "Zookeeper", [], "Feed the giraffes.")
    with match.site.pg.connect() as c:
        c.execute("INSERT INTO job_match (job_id, kin, terms, counts, reads, source, version, changed_at) "
                  "VALUES (%s, %s, %s, %s, '', '', 1, now())", (r.job_id, r.kin, r.terms, r.counts))  # fmt: skip
        c.execute("DELETE FROM job_match WHERE job_id = %s", (ids["swe"],))
        c.commit()
    assert match("giraffes").json()["jobs"] == []
    match.keeper._swept = -1e9
    match.keeper.refresh()
    matching._lists._kept.clear()  # a list is remembered for a few minutes, so that its pages agree
    assert [j["id"] for j in match("giraffes").json()["jobs"]] == [ids["fill1"]]
    assert ids["swe"] not in match.keeper.board.ids()


def test_until_the_rows_are_loaded_it_says_so(site, monkeypatch):
    monkeypatch.setattr(matching, "keeper", matching.Keeper())
    r = site.post("/api/match", json={"resume": RESUME})
    assert r.status_code == 503 and r.json()["error"]["code"] == "starting" and r.headers["retry-after"]


def test_it_waits_until_most_jobs_have_a_row(site, monkeypatch):
    _write(site.pg, site.ids)
    keeper = matching.Keeper()
    keeper.refresh()
    assert len(keeper.board) == len(TEXTS) and not keeper.ready  # the poller has only begun
    with site.pg.connect() as c:
        for (i,) in [(i,) for name, i in site.ids.items() if not name.startswith("source") and name not in TEXTS]:
            r, _ = b.job_row(i, "Acme", "Software Engineer", [], "")
            c.execute("INSERT INTO job_match (job_id, kin, terms, counts, reads, source, version, changed_at) "
                      "VALUES (%s, %s, %s, %s, '', '', 1, now())", (r.job_id, r.kin, r.terms, r.counts))  # fmt: skip
        c.commit()
    keeper.refresh()
    assert keeper.ready


def test_the_loop_forgets_people_and_keeps_going_when_the_database_is_away(monkeypatch):
    keeper, turns = matching.Keeper(), []
    monkeypatch.setattr(matching.model, "load", lambda: None)
    monkeypatch.setattr(matching, "forget_old", lambda: turns.append("forget"))

    def refresh():
        turns.append("read")
        if turns.count("read") == 2:
            keeper._stop.set()
        raise OSError("no database")

    monkeypatch.setattr(keeper, "refresh", refresh)
    monkeypatch.setattr(keeper._stop, "wait", lambda _: None)
    keeper._loop()
    assert turns == ["forget", "read"] * 2


def test_too_many_at_once_are_told_to_wait(match, monkeypatch):
    monkeypatch.setattr(matching, "_waiting", matching.threading.BoundedSemaphore(1))
    matching._waiting.acquire()
    assert match().status_code == 503


def test_the_loader_reads_in_chunks_and_misses_none(match, monkeypatch):
    monkeypatch.setattr(matching, "CHUNK", 2)  # every row has the same time: the id breaks the tie
    fresh = matching.Keeper()
    fresh.refresh()
    assert fresh.board.ids() == match.keeper.board.ids() and len(fresh.board) == len(TEXTS)


def test_recent_things_are_forgotten(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(matching.time, "monotonic", lambda: now[0])
    kept = matching._Recent(2)
    for k in (b"a", b"b", b"c"):
        kept.put(k, k)
    assert kept.get(b"a") is None and kept.get(b"c") == b"c"
    now[0] = matching.RECENT + 1
    assert kept.get(b"c") is None and not kept._kept


def test_the_web_role_reads_match_rows_but_no_text(web_conn):
    web_conn.execute("SELECT terms, vec FROM job_match")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        web_conn.execute("SELECT text FROM job_text")


def test_numbers_unpacks_what_postgres_packs(web_conn):
    row = web_conn.execute("SELECT string_agg(int8send(x), ''::bytea) AS ids FROM unnest(ARRAY[1, 7000000000]) x").fetchone()
    assert matching._numbers(row["ids"]).tolist() == [1, 7_000_000_000] and matching._numbers(None).dtype == np.int64
