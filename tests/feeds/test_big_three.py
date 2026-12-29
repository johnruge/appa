"""Greenhouse, Lever and Ashby boards: dates and structured facts, from trimmed real responses."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from appa.feeds import FeedOptions, boards_registry
from appa.feeds.boards import ashby, greenhouse, lever

GH = "https://boards-api.greenhouse.io/v1/boards/figma/jobs"
LEVER = "https://api.lever.co/v0/postings/palantir"
ASHBY = "https://api.ashbyhq.com/posting-api/job-board/ramp"


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    """Paging delays are skipped offline."""
    monkeypatch.setattr(lever.time, "sleep", lambda s: None)


def test_greenhouse_uses_first_published_and_one_request(feed_http, load_fixture):
    feed_http[GH] = load_fixture("greenhouse.json")
    out = greenhouse.fetch("figma")
    assert [x.posted_at for x in out] == [date(2026, 12, 8), date(2025, 1, 28), date(2025, 7, 21)]
    first = out[0]
    assert (first.company, first.title, first.ats, first.ats_job_id) == (
        "Figma",
        "Account Executive, Emerging Enterprise",
        "greenhouse",
        "6280374004",
    )
    assert first.location == "San Francisco, CA • New York, NY • United States"
    assert first.description.startswith("Figma is growing") and "&lt;" not in first.description
    assert first.hints == {"category": "Sales"}
    (call,) = feed_http.calls
    assert call.url.params["content"] == "true"


def test_greenhouse_metadata_hints(feed_http):
    row = {
        "id": 7,
        "title": "Analyst",
        "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/7",
        "first_published": "2026-12-01T00:00:00Z",
        "metadata": [
            {"name": "Employment Type", "value": "Full-time"},
            {"name": "Remote Status", "value": "Hybrid"},
            {"name": "Salary Range", "value": "$70,000 - $85,000"},
            {"name": "Clearance", "value": "None"},
            {"name": "Workplace", "value": None},
            "junk",
        ],
    }
    feed_http[GH] = {"jobs": [row]}
    (x,) = greenhouse.fetch("figma")
    assert x.hints == {"employment_type": "full_time", "remote": "hybrid", "salary": "$70,000 - $85,000"}
    assert x.company == "figma"  # no company_name: the slug


def test_greenhouse_since_and_cap(feed_http, load_fixture):
    feed_http[GH] = load_fixture("greenhouse.json")
    assert [x.ats_job_id for x in greenhouse.fetch("figma", FeedOptions(since=date(2025, 6, 1)))] == [
        "6280374004",
        "5579204004",
    ]
    assert len(greenhouse.fetch("figma", FeedOptions(max_results=1))) == 1


def test_lever_created_at_and_hints(feed_http, load_fixture):
    feed_http[LEVER] = load_fixture("lever.json")
    out = lever.fetch("palantir")
    assert len(out) == 3 and len(feed_http.calls) == 1  # short page: no second request
    a = out[0]
    assert a.ats == "lever" and a.company == "palantir" and a.title == "Administrative Business Partner"
    assert a.url == "https://jobs.lever.co/palantir/6ed76ce8-4156-4b60-b120-403538bd66cd"
    assert a.posted_at == datetime.fromtimestamp(1786469891368 / 1000, tz=UTC).date()
    assert a.hints == {
        "employment_type": "full_time",
        "remote": "hybrid",
        "country": "SG",
        "category": "Administrative",
    }
    assert out[1].hints["remote"] == "no" and out[1].location == "London, United Kingdom"
    assert out[2].hints["employment_type"] == "contract"  # "Fixed-Term"
    assert a.key == "lever:6ed76ce8-4156-4b60-b120-403538bd66cd"


def test_lever_rejects_links_off_lever(feed_http, load_fixture):
    import json

    rows = json.loads(load_fixture("lever.json"))
    rows[0]["hostedUrl"] = "https://evil.example/palantir/x"
    feed_http[LEVER] = rows
    assert [x.ats_job_id for x in lever.fetch("palantir")] == [r["id"] for r in rows[1:]]


def test_ashby_published_at_and_hints(feed_http, load_fixture):
    feed_http[ASHBY] = load_fixture("ashby.json")
    out = ashby.fetch("ramp")
    assert feed_http.calls[0].url.params["includeCompensation"] == "true"
    assert [x.posted_at for x in out] == [date(2026, 12, 19), date(2026, 12, 19), date(2026, 9, 23), date(2026, 10, 26)]
    london, toronto, nyc, stockholm = out
    assert london.hints == {
        "employment_type": "full_time",
        "remote": "no",
        "salary": "£92K - £126K",
        "country": "United Kingdom",
        "category": "Marketing",
    }
    assert toronto.hints["remote"] == "hybrid"  # workplaceType wins over isRemote
    assert nyc.hints["remote"] == "yes" and nyc.hints["country"] == "USA"
    assert "salary" not in stockholm.hints
    assert london.ats == "ashby" and london.company == "ramp" and london.description


def test_ashby_unlisted_and_bad_rows(feed_http):
    good = {"id": "a", "title": "Nurse", "jobUrl": "https://jobs.ashbyhq.com/ramp/a", "employmentType": "Intern"}
    feed_http[ASHBY] = {
        "jobs": [
            good,
            good | {"id": "b", "isListed": False},
            good | {"id": "c", "jobUrl": "javascript:alert(1)"},
            {"title": "no id"},
            "junk",
        ]
    }
    (x,) = ashby.fetch("ramp")
    assert x.ats_job_id == "a" and x.hints == {"employment_type": "internship", "level": "intern"}


@pytest.mark.parametrize("mod", [greenhouse, lever, ashby])
@pytest.mark.parametrize("slug", ["../x", "a/b", "", "x" * 200])
def test_bad_slugs_make_no_request(mod, slug, feed_http):
    with pytest.raises(ValueError):
        mod.fetch(slug)
    assert feed_http.calls == []


def test_board_of():
    assert greenhouse.board_of("https://job-boards.greenhouse.io/figma/jobs/1") == "figma"
    assert lever.board_of("https://jobs.lever.co/palantir/6ed76ce8-4156-4b60-b120-403538bd66cd") == "palantir"
    assert ashby.board_of("https://jobs.ashbyhq.com/ramp/a6f959cb-1076-40d5-bfd1-7293cc77826b") == "ramp"
    assert greenhouse.board_of("https://evil.example/figma") is None


def test_registered_as_allowed():
    for name in ("greenhouse", "lever", "lever_eu", "ashby"):
        assert boards_registry()[name].public_use == "allowed"
