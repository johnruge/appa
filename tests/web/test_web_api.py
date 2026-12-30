"""The public API against the seeded board, served as appa_web."""

import psycopg
import pytest
from webseed import JOBS, MARKER, SIGHTING_URL

LIVE_PUBLIC = {n for n, (_, f) in JOBS.items() if f.get("public", True) and "closed_at" not in f}


def names(site, jobs) -> list[str]:
    """The seed names of a list of jobs from the API."""
    back = {v: k for k, v in site.ids.items()}
    return [back[j["id"]] for j in jobs]


def ok(site, path, **params) -> dict:
    """GET that must succeed; returns the JSON."""
    r = site.get(path, params=params)
    assert r.status_code == 200, (path, params, r.text)
    return r.json()


def test_the_app_reads_as_appa_web(site):
    from appa.store import db

    with db.connect() as conn:
        assert conn.execute("SELECT current_user AS u").fetchone()["u"] == "appa_web"


# ---- /api/jobs ------------------------------------------------------------------------------------------


def test_jobs_lists_live_public_jobs_newest_first(site):
    page = ok(site, "/api/jobs")
    assert set(page) == {"jobs", "next_cursor", "reading", "total_estimate"}
    got = names(site, page["jobs"])
    assert set(got) == LIVE_PUBLIC
    assert got[0] == "swe" and got[-1] == "old"  # undated (backfilled) jobs come last
    assert page["next_cursor"] is None
    assert page["total_estimate"] == len(LIVE_PUBLIC)
    job = page["jobs"][0]
    assert job["title"] == "Software Engineer I" and job["url"].startswith("https://boards.greenhouse.io/")
    assert job["closed"] is False and job["reposted"] is False and job["close_match"] is False


def test_jobs_filters(site):
    assert names(site, ok(site, "/api/jobs", level="new_grad")["jobs"]) == ["ng"]
    assert set(names(site, ok(site, "/api/jobs", level="new_grad,mixed")["jobs"])) == {"ng", "senior"}
    assert names(site, ok(site, "/api/jobs", sponsorship="yes", workplace="remote")["jobs"]) == ["swe"]
    assert names(site, ok(site, "/api/jobs", region="ny")["jobs"]) == ["ng"]
    assert names(site, ok(site, "/api/jobs", place="US-NY/New York")["jobs"]) == ["ng"]
    assert names(site, ok(site, "/api/jobs", family="data_ml")["jobs"]) == ["ng"]
    page = ok(site, "/api/jobs", window="1d", q="senior software")
    assert names(site, [j for j in page["jobs"] if not j["close_match"]]) == ["senior"]


def test_jobs_search_says_how_it_read_the_query(site):
    page = ok(site, "/api/jobs", q="new grad data analyst")
    assert names(site, page["jobs"])[0] == "ng"
    assert page["reading"]["levels"] == ["new_grad"]
    assert page["reading"]["summary"]
    off = ok(site, "/api/jobs", q="new grad data analyst", level_words="off")
    assert off["reading"]["levels"] == []


def test_jobs_pages_follow_the_cursor_without_gaps_or_repeats(site):
    seen, cursor, pages = [], None, 0
    while True:
        params = {"limit": "5", **({"cursor": cursor} if cursor else {})}
        page = ok(site, "/api/jobs", **params)
        assert len(page["jobs"]) <= 5
        seen += names(site, page["jobs"])
        pages += 1
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert pages == 4
    assert len(seen) == len(set(seen)) and set(seen) == LIVE_PUBLIC
    numbered = [names(site, ok(site, "/api/jobs", limit="5", page=str(n))["jobs"]) for n in range(1, 6)]
    assert sum(numbered, []) == seen and numbered[4] == []  # the same order by number, and nothing past the end


@pytest.mark.parametrize(
    ("params", "says"),
    [
        ({"nope": "1"}, "nope is not a parameter here"),
        ({"<script>": "1"}, "a parameter is not a parameter here"),
        ({"level": "boss"}, "level must be one of"),
        ({"limit": "51"}, "limit must be between 1 and 50"),
        ({"limit": "ten"}, "limit must be a whole number"),
        ({"window": "yesterday"}, "window must be"),
        ({"window": "2026-02-30"}, "window date is not a real date"),
        ({"cursor": "not a cursor"}, "cursor is not valid"),
        ({"cursor": "AAAA"}, "cursor is not valid"),
        ({"page": "0"}, "page must be between 1 and 200"),
        ({"page": "201"}, "page must be between 1 and 200"),
        ({"page": "two"}, "page must be a whole number"),
        ({"page": "2", "cursor": "fDc"}, "use page or cursor, not both"),
        ({"level": "senior"}, "level must be one of"),  # the board has none
        ({"country": "US"}, "country is not a parameter here"),  # every job is in the U.S.
        ({"region": "NYC"}, "region must be a two-letter code"),
        ({"place": "new york"}, "place must be a U.S. state"),
        ({"place": "GB/London"}, "place must be a U.S. state"),
        ({"place": "US-NY/<script>"}, "place must be a U.S. state"),
        (
            {"place": ",".join(f"US-{s}" for s in ["NY", "CA", "TX", "WA", "MA", "IL", "CO", "GA", "FL", "PA", "OR"])},
            "place takes at most 10",
        ),
        ({"salary_min": "-5"}, "salary_min must be between"),
        ({"deadline_within": "9999"}, "deadline_within must be between"),
        ({"hide_reposts": "maybe"}, "hide_reposts must be true or false"),
        ({"family": "wizardry"}, "family has a value we don't know"),
        ({"q": "x" * 201}, "q must be at most 200 characters"),
        ({"q": "x" * 600}, "q is too long"),
    ],
)
def test_jobs_bad_parameters_are_clear_400s(site, params, says):
    r = site.get("/api/jobs", params=params)
    assert r.status_code == 400, r.text
    body = r.json()
    assert body["error"]["code"] == "bad_request"
    assert says in body["error"]["message"]
    assert r.headers["cache-control"] == "no-store"
    assert "<script>" not in r.text


def test_repeated_parameters_are_refused(site):
    r = site.get("/api/jobs?level=entry&level=senior")
    assert r.status_code == 400
    assert "more than once" in r.json()["error"]["message"]


def test_hostile_queries_are_just_text(site):
    for q in ("'; DROP TABLE jobs; --", "a\x00b", "%' OR 1=1 --", "\\", "&|!():*", "ñandú 🚀"):
        r = site.get("/api/jobs", params={"q": q})
        assert r.status_code == 200, (q, r.text)
    assert ok(site, "/api/stats")["jobs_live"] == len(LIVE_PUBLIC)


# ---- /api/jobs/{id} -------------------------------------------------------------------------------------


def test_one_job_has_its_evidence_dates_and_sources(site):
    job = ok(site, f"/api/jobs/{site.ids['swe']}")
    assert job["id"] == site.ids["swe"] and job["title"] == "Software Engineer I"
    assert {(e["tag"], e["value"]) for e in job["evidence"]} == {("level", "entry"), ("sponsorship", "yes")}
    assert any("H-1B" in e["snippet"] for e in job["evidence"])
    assert job["dropped_at"] and job["first_seen_at"] and "posted_at" in job
    assert job["last_checked_at"]
    # Only sources we may show are named, and a sighting's own link is never sent.
    assert [(s["kind"], s["name"]) for s in job["sources"]] == [("board", "greenhouse")]
    assert SIGHTING_URL not in str(job)


def test_a_job_says_whether_its_posting_was_read(site, pg):
    assert ok(site, f"/api/jobs/{site.ids['swe']}")["posting_read"] is True
    with pg.connect("poller") as c:
        c.execute("UPDATE jobs SET has_text = false WHERE id = %s", (site.ids["closed"],))
    assert ok(site, f"/api/jobs/{site.ids['closed']}")["posting_read"] is False


def test_a_closed_job_is_kept_and_marked(site):
    job = ok(site, f"/api/jobs/{site.ids['closed']}")
    assert job["closed"] is True and job["closed_at"]


def test_private_and_missing_jobs_are_404(site):
    for ident in (site.ids["private"], 999_999_999):
        r = site.get(f"/api/jobs/{ident}")
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    "ident", ["0", "-1", "abc", "1.5", "01", "9" * 19, "9" * 30, "1%20OR%201=1", "1%0A", "%EF%BC%91"]
)
def test_job_ids_are_checked(site, ident):
    r = site.get(f"/api/jobs/{ident}")
    assert r.status_code == 400, ident
    assert r.json()["error"]["message"] == "a job id is a whole number"


def test_one_job_takes_no_parameters(site):
    assert site.get(f"/api/jobs/{site.ids['swe']}?x=1").status_code == 400


def test_sources_are_left_out_rather_than_failing_without_the_grant(site):
    with site.pg.connect("owner") as c:
        c.execute("REVOKE SELECT ON job_sightings FROM appa_web")
        c.commit()
    job = ok(site, f"/api/jobs/{site.ids['swe']}")
    assert job["sources"] == [] and job["evidence"]


# ---- /api/facets, /api/stats, /health -------------------------------------------------------------------


def test_facets_count_each_value_ignoring_its_own_filter(site):
    out = ok(site, "/api/facets", level="new_grad")
    assert set(out) == {"level", "family", "sponsorship", "workplace", "job_type"}
    assert out["level"]["new_grad"] == 1
    assert out["level"]["entry"] == sum(1 for n in LIVE_PUBLIC if JOBS[n][1].get("level") == "entry")
    assert out["family"]["data_ml"] == 1 and out["family"]["software"] == 0  # other facets use the level filter
    assert out["level"]["unconfirmed"] == 0  # every known value is present


def test_facets_take_no_paging(site):
    r = site.get("/api/facets", params={"cursor": "abc"})
    assert r.status_code == 400 and "cursor is not a parameter here" in r.json()["error"]["message"]


def test_places_lists_live_places_with_their_job_counts(site):
    body = ok(site, "/api/places")
    got = {p["place"]: p["jobs"] for p in body["places"]}
    assert got == {"US-NY": 1, "US-NY/New York": 1}  # states and cities only: every job is in the U.S.
    assert site.get("/api/places", params={"q": "x"}).status_code == 400


def test_stats(site):
    site.get("/api/jobs")
    out = ok(site, "/api/stats")
    assert out["jobs_live"] == len(LIVE_PUBLIC)
    assert 1 <= out["new_today"] <= len(LIVE_PUBLIC)
    assert out["sources_read_last_day"] == 1  # the failed read doesn't count
    assert out["last_read_at"]
    server = out["server"]
    assert server["requests"] >= 1 and server["errors"] == 0
    assert set(server["latency_ms"]) == {"p50", "p95"}


def test_health(site):
    r = site.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert r.headers["cache-control"] == "no-store"
    assert site.get("/health?verbose=1").status_code == 400


# ---- caching --------------------------------------------------------------------------------------------


def test_etag_and_304(site):
    r = site.get("/api/jobs", params={"level": "entry"})
    tag = r.headers["etag"]
    assert tag.startswith('W/"') and r.headers["cache-control"].startswith("public, max-age=30")
    again = site.get("/api/jobs", params={"level": "entry"}, headers={"If-None-Match": tag})
    assert again.status_code == 304 and again.content == b"" and again.headers["etag"] == tag
    strong = tag.removeprefix("W/")
    for sent in (strong, strong[:-1] + '-gzip"', f'"other", {tag}', "*"):
        assert site.get("/api/jobs", params={"level": "entry"}, headers={"If-None-Match": sent}).status_code == 304
    assert site.get("/api/jobs", params={"level": "entry"}, headers={"If-None-Match": '"nope"'}).status_code == 200
    other = site.get("/api/jobs", params={"level": "mixed"})
    assert other.headers["etag"] != tag
    detail = site.get(f"/api/jobs/{site.ids['swe']}")
    assert detail.headers["cache-control"].startswith("public, max-age=60")
    assert (
        site.get(f"/api/jobs/{site.ids['swe']}", headers={"If-None-Match": detail.headers["etag"]}).status_code == 304
    )


def test_errors_are_never_cached(site):
    for path in ("/api/jobs?level=x", "/api/jobs/999999999", "/nope"):
        assert site.get(path).headers["cache-control"] == "no-store", path


# ---- the posting text never leaves --------------------------------------------------------------------


def test_responses_never_include_the_posting_text(site):
    paths = ["/api/jobs", "/api/jobs?q=software", "/api/jobs?q=data+analyst", "/api/facets", "/api/stats"]
    paths += [f"/api/jobs/{i}" for n, i in site.ids.items() if not n.startswith("source")]
    for path in paths:
        r = site.get(path)
        assert r.status_code in (200, 404), path
        assert MARKER not in r.text and "full description" not in r.text, path
        assert '"text"' not in r.text and "job_text" not in r.text, path


def test_a_job_carries_its_main_points_and_none_when_there_are_none(site, pg):
    with pg.connect() as c:
        c.execute("INSERT INTO job_points (job_id, duties, asks, more, hash, version) VALUES (%s, %s, %s, 4, 'h', 1)",
                  (site.ids["swe"], ["Build internal tools"], ["A degree or equal experience"]))  # fmt: skip
        c.commit()
    job = ok(site, f"/api/jobs/{site.ids['swe']}")
    assert job["duties"] == ["Build internal tools"] and job["asks"] == ["A degree or equal experience"]
    assert job["more_points"] == 4
    other = ok(site, f"/api/jobs/{site.ids['ng']}")
    assert other["duties"] == [] and other["asks"] == [] and other["more_points"] == 0


def test_the_web_role_cannot_read_posting_text(web_conn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        web_conn.execute("SELECT text FROM job_text").fetchall()
