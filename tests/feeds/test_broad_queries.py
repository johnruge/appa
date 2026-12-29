"""Keyword-search sources ask for early-career jobs of every kind unless the caller picks its own queries."""

from __future__ import annotations

import pytest

from appa.feeds import FeedOptions
from appa.feeds.lists import adzuna, themuse, usajobs
from appa.feeds.queries import BROAD, queries_for


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    """Fake keys, no sleeping."""
    for k, v in {
        "USAJOBS_API_KEY": "k",
        "USAJOBS_EMAIL": "jobs@example.com",
        "ADZUNA_APP_ID": "id",
        "ADZUNA_APP_KEY": "key",
        "THEMUSE_API_KEY": "muse",
    }.items():
        monkeypatch.setenv(k, v)
    for mod in (usajobs, adzuna, themuse):
        monkeypatch.setattr(mod.time, "sleep", lambda s: None)


def test_queries_for():
    assert queries_for(FeedOptions()) == BROAD
    assert queries_for(FeedOptions(queries=("nurse",))) == ("nurse",)
    assert not any("software" in q for q in BROAD)
    assert {"entry level", "new grad", "graduate program", "junior", "trainee", "associate"} <= set(BROAD)


def _usajobs_item(i: int, paths: list[str]) -> dict:
    """One USAJOBS result with the given hiring paths."""
    return {
        "MatchedObjectId": str(i),
        "MatchedObjectDescriptor": {
            "PositionTitle": f"Analyst {i}",
            "PositionURI": f"https://www.usajobs.gov/job/{i}",
            "OrganizationName": "Agency",
            "UserArea": {"Details": {"HiringPath": paths}},
        },
    }


def test_usajobs_default_runs_pathways_then_broad_words(feed_http):
    page = {
        "SearchResult": {
            "SearchResultItems": [_usajobs_item(1, ["graduates", "public"]), _usajobs_item(2, ["student"])],
            "UserArea": {"NumberOfPages": "1"},
        }
    }
    feed_http[usajobs.URL] = page
    out = usajobs.fetch(FeedOptions())
    first, *rest = feed_http.calls
    assert first.url.params["HiringPath"] == "graduates;student" and "Keyword" not in first.url.params
    assert [c.url.params["Keyword"] for c in rest] == list(BROAD)
    assert [x.hints.get("level") for x in out] == ["new_grad", "intern"]


def test_usajobs_own_queries_skip_pathways(feed_http):
    feed_http[usajobs.URL] = {"SearchResult": {"SearchResultItems": [], "UserArea": {"NumberOfPages": "0"}}}
    usajobs.fetch(FeedOptions(queries=("nurse",)))
    assert [c.url.params.get("Keyword") for c in feed_http.calls] == ["nurse"]


def test_adzuna_default_uses_broad_words(feed_http):
    feed_http["https://api.adzuna.com/v1/api/jobs/us/search/"] = {"results": []}
    adzuna.fetch(FeedOptions())
    assert [c.url.params["what"] for c in feed_http.calls] == list(BROAD)[: len(feed_http.calls)]
    assert len(feed_http.calls) == min(len(BROAD), adzuna.MAX_CALLS)


def test_themuse_asks_every_category_entry_and_intern(feed_http):
    feed_http[themuse.URL] = {"results": [], "page_count": 0}
    themuse.fetch(FeedOptions())
    q = feed_http.calls[0].url.params
    assert q.get_list("level") == ["Entry Level", "Internship"] and "category" not in q
