"""Board discovery runs offline: a mock transport stands in for every ATS and dataset."""

from __future__ import annotations

import json
import sqlite3

import httpx
import pytest

from appa.feeds import discover as d
from appa.feeds.discover import Board

GH = "https://boards-api.greenhouse.io/v1/boards/"
ASHBY = "https://api.ashbyhq.com/posting-api/job-board/"
LEVER = "https://api.lever.co/v0/postings/"


class Clock:
    """A fake clock that sleep() moves forward."""

    def __init__(self):
        """Start at zero with no sleeps."""
        self.now, self.slept = 0.0, []

    def __call__(self) -> float:
        """The current fake time."""
        return self.now

    def sleep(self, s: float) -> None:
        """Advance the fake time."""
        self.slept.append(round(s, 3))
        self.now += s


def _mock(status: dict[str, int] | None = None) -> httpx.MockTransport:
    """A transport answering 200 '{}' (or the status given per host)."""
    return httpx.MockTransport(lambda r: httpx.Response((status or {}).get(r.url.host, 200), json={}))


def test_site_of():
    assert d.site_of("nvidia.wd5.myworkdayjobs.com") == "wd5.myworkdayjobs.com"
    assert d.site_of("boards-api.greenhouse.io") == "greenhouse.io"
    assert d.site_of("careers-x.icims.com") == "icims.com"


def test_polite_paces_per_site_and_caps():
    clock = Clock()
    t = d.Polite(_mock(), cap=4, pace=1.0, sleep=clock.sleep, clock=clock)
    with httpx.Client(transport=t) as c:
        c.get("https://a.wd5.myworkdayjobs.com/x")
        c.get("https://b.wd5.myworkdayjobs.com/x")  # same Workday cluster: waits its turn
        c.get("https://api.lever.co/x")  # another site: no wait
        assert clock.slept == [1.0]
        c.get("https://api.lever.co/y")
        with pytest.raises(d.Budget):
            c.get("https://api.lever.co/z")
    assert t.count == 4 and t.by_host == {"wd5.myworkdayjobs.com": 2, "lever.co": 2}


def test_polite_stops_a_site_after_429():
    t = d.Polite(_mock({"api.ashbyhq.com": 429}), pace=0, sleep=lambda s: None)
    with httpx.Client(transport=t) as c:
        assert c.get("https://api.ashbyhq.com/a").status_code == 429
        with pytest.raises(d.Budget):
            c.get("https://api.ashbyhq.com/b")
        assert c.get("https://api.lever.co/a").status_code == 200
    assert t.stopped == {"ashbyhq.com"} and t.count == 2


def test_clean_drops_private_sites_unknown_ats_and_case_duplicates():
    rows = [
        Board("workday", "nvidia:wd5:NVIDIAExternalCareerSite", "NVIDIA"),
        Board("workday", "nvidia:wd5:nvidiaexternalcareersite", ""),
        Board("workday", "walmart:wd504:non-workdayinternal", "Walmart"),
        Board("workday", "cvshealth:wd1:private_postings_intern_conversion_only", "CVS"),
        Board("workday", "boeing:wd1:external_recall", "Boeing"),
        Board("greenhouse", "Figma", ""),
        Board("greenhouse", "figma", "Figma"),
        Board("nosuchats", "x", "X"),
        Board("lever", "", "Empty"),
    ]
    assert d.clean(rows) == [
        Board("greenhouse", "figma", "Figma"),  # the duplicate that has a company name wins
        Board("workday", "nvidia:wd5:NVIDIAExternalCareerSite", "NVIDIA"),
    ]


def test_seed_file_round_trip(tmp_path):
    path = tmp_path / "seeds" / "boards.csv"
    assert d.read_seeds(path) == []
    assert d.write_seeds([Board("lever", "palantir", "Palantir, Inc."), Board("ashby", "ramp", "Ramp")], path) == 2
    assert path.read_text().splitlines()[0] == "ats,slug,company"
    assert d.read_seeds(path) == [Board("ashby", "ramp", "Ramp"), Board("lever", "palantir", "Palantir, Inc.")]


def test_from_sqlite_reads_three_columns_read_only(tmp_path):
    db = tmp_path / "appa.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE boards (id INTEGER PRIMARY KEY, ats TEXT, slug TEXT, company TEXT, secret TEXT)")
    conn.execute("INSERT INTO boards (ats, slug, company, secret) VALUES ('ashby', 'ramp', 'Ramp', 'x')")
    conn.commit()
    conn.close()
    assert d.from_sqlite(db) == [Board("ashby", "ramp", "Ramp")]


def test_boards_in_text():
    text = (
        json.dumps(
            [
                {"url": "https://job-boards.greenhouse.io/figma/jobs/1"},
                {"url": "https://jobs.ashbyhq.com/ramp/a6f959cb-1076-40d5-bfd1-7293cc77826b"},
                {"url": "https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite/job/x_JR1"},
                {"url": "https://www.linkedin.com/jobs/view/1"},
            ]
        )
        + " see [apply](https://jobs.lever.co/palantir/6ed76ce8-4156-4b60-b120-403538bd66cd)."
    )
    assert set(d.boards_in(text)) == {
        Board("greenhouse", "figma"),
        Board("ashby", "ramp"),
        Board("workday", "nvidia:wd5:NVIDIAExternalCareerSite"),
        Board("lever", "palantir"),
    }


def test_from_lists_skips_unreadable_files(feed_http):
    feed_http["https://lists.example/a.json"] = '[{"url": "https://job-boards.greenhouse.io/figma/jobs/1"}]'
    feed_http["https://lists.example/b.md"] = httpx.Response(500)
    got = d.from_lists(["https://lists.example/a.json", "https://lists.example/b.md"])
    assert got == [Board("greenhouse", "figma")]
    assert len(feed_http.calls) == 3  # the broken file is tried twice


def test_yc_companies(feed_http):
    feed_http[d.YC_HIRING] = [
        {"name": "Ramp", "slug": "ramp", "website": "https://ramp.com"},
        {"name": "Circuit Hub Inc", "slug": "circuit-hub", "website": "https://www.circuithub.com/x"},
        {"name": "X", "slug": "x", "website": ""},
        "junk",
    ]
    assert d.yc_companies() == [
        d.Company("Ramp", ("ramp",)),
        d.Company("Circuit Hub Inc", ("circuithub",)),  # domain, YC slug and name agree
    ]


def test_verify_keeps_boards_with_jobs_and_skips_forbidden_ats(feed_http):
    feed_http[GH + "figma/jobs"] = {"jobs": [{"id": 1, "company_name": "Figma"}]}
    feed_http[GH + "empty/jobs"] = {"jobs": []}
    feed_http[ASHBY + "ramp"] = {"jobs": [{"id": "a", "isListed": True}, {"id": "b", "isListed": False}]}
    feed_http[LEVER + "palantir"] = [{"id": "x"}]
    feed_http[("POST", "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs")] = {
        "total": 12,
        "jobPostings": [{"title": "A"}],
    }
    got = d.verify(
        [
            Board("greenhouse", "figma"),
            Board("greenhouse", "empty"),
            Board("greenhouse", "gone"),  # 404
            Board("ashby", "ramp", "Ramp"),
            Board("lever", "palantir"),
            Board("workday", "acme:wd5:External"),
            Board("smartrecruiters", "BoschGroup"),  # forbidden: never asked
        ]
    )
    assert sorted(got, key=lambda b: b.ats) == [
        Board("ashby", "ramp", "Ramp"),
        Board("greenhouse", "figma", "Figma"),
        Board("lever", "palantir", "palantir"),
        Board("workday", "acme:wd5:External", "Acme"),
    ]
    assert not any("smartrecruiters" in str(c.url) for c in feed_http.calls)


def test_probe_stops_at_first_hit_and_checks_greenhouse_names(feed_http):
    feed_http[ASHBY + "ramp"] = {"jobs": [{"id": "a"}]}
    feed_http[GH + "acme/jobs"] = {"jobs": [{"id": 1, "company_name": "Acme"}]}
    feed_http[GH + "delta/jobs"] = {"jobs": [{"id": 1, "company_name": "Delta Air Lines"}]}
    got = d.probe([d.Company("Ramp", ("ramp",)), d.Company("Acme", ("acme",)), d.Company("Delta Labs", ("delta",))])
    assert got == [Board("ashby", "ramp", "Ramp"), Board("greenhouse", "acme", "Acme")]
    asked = [str(c.url) for c in feed_http.calls]
    assert not any("greenhouse.io/v1/boards/ramp" in u for u in asked)  # found on Ashby: not asked again


def test_main_end_to_end(tmp_path, monkeypatch):
    out = tmp_path / "boards.csv"
    d.write_seeds([Board("greenhouse", "figma", "Figma"), Board("greenhouse", "gone", "Gone")], out)

    def answer(r: httpx.Request) -> httpx.Response:
        """Figma lists a job; everything else is not found."""
        if str(r.url) == GH + "figma/jobs":
            return httpx.Response(200, json={"jobs": [{"id": 1, "company_name": "Figma"}]})
        return httpx.Response(404, json={})

    monkeypatch.setattr(d.http, "check_url", lambda url: None)
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    monkeypatch.setattr(d, "GUESSES", ())
    monkeypatch.setattr(d.http, "_transport", None)
    assert d.main(["--out", str(out), "--no-yc", "--no-lists"], transport=httpx.MockTransport(answer)) == 0
    assert d.read_seeds(out) == [Board("greenhouse", "figma", "Figma")]


def test_progress_file_resumes_without_asking_again(feed_http, tmp_path, monkeypatch):
    path = tmp_path / "progress.csv"
    feed_http[GH + "figma/jobs"] = {"jobs": [{"id": 1, "company_name": "Figma"}]}
    feed_http[GH + "busy/jobs"] = httpx.Response(429)
    monkeypatch.setattr(d, "PROGRESS", d.Progress(path))
    assert d.measure(Board("greenhouse", "figma")) == (1, "Figma")
    assert d.measure(Board("greenhouse", "gone")) is None
    assert d.measure(Board("greenhouse", "busy")) is None  # a 429 is not remembered
    asked = len(feed_http.calls)
    monkeypatch.setattr(d, "PROGRESS", d.Progress(path))  # a new run reads the file back
    assert d.measure(Board("greenhouse", "figma")) == (1, "Figma")
    assert d.measure(Board("greenhouse", "gone")) is None
    assert len(feed_http.calls) == asked
    assert d.PROGRESS.done == {("greenhouse", "figma"): (1, "Figma"), ("greenhouse", "gone"): None}
