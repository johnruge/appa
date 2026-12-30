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
    assert first.location == "San Francisco, CA; New York, NY; United States"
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


def _gh(where: str | None, offices: list[tuple[str, str | None]] = (), **more) -> dict:
    """One Greenhouse posting at `where`, with its offices as (name, address)."""
    return {
        "id": 7,
        "title": "Analyst",
        "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/7",
        "location": {"name": where},
        "offices": [{"id": i, "name": n, "location": a} for i, (n, a) in enumerate(offices)],
    } | more


NOVATO = ("Novato, California", "Novato, California, United States")


@pytest.mark.parametrize(
    "where,offices,location,country",
    [
        # a bare city or office name gets the address of the office it names
        ("Dublin", [("Dublin - Office", "Dublin, Ohio, United States")], "Dublin, Ohio, United States", None),
        ("Cambridge", [("MA", "Cambridge, Massachusetts, United States")], None, None),
        ("HQ", [("HQ", "Austin, Texas, United States")], "HQ (Austin, Texas, United States)", None),
        (
            "Cambridge",
            [("MA", "Cambridge, Massachusetts, United States"), ("UK", "Cambridge, England, United Kingdom")],
            "Cambridge",
            None,
        ),
        # the location wins over the office: 2K lists Montréal jobs under its Novato office
        ("Montréal, Quebec, Canada", [NOVATO], "Montréal, Quebec, Canada", None),
        # no country in the location: the offices' one country
        ("Plant 4 - Onsite", [("United States", "United States")], "Plant 4 - Onsite", "United States"),
        ("Multiple Locations", [NOVATO, ("Texas", "Texas, USA")], "Multiple Locations", "USA"),
        ("Multiple Locations", [NOVATO, ("Dublin", "Dublin, Ireland")], "Multiple Locations", None),
        ("Multiple Locations", [NOVATO, ("Pune", "Pune")], "Multiple Locations", None),
        # an office without an address, named after its country (Stripe)
        ("N/A", [("US", None)], "N/A", "US"),
        ("LOCATION", [("Canada Locations", None)], "LOCATION", "Canada"),
        ("US", [("US", None)], "US", None),
        ("N/A", [("Remote US", None), ("Sales", None)], "N/A", None),
        ("Remote", [("Canada Locations", None)], "Remote", None),
        ("", [NOVATO], "", "United States"),
        (None, [], "", None),
        # an office says little about where a remote job can be done from
        ("Remote", [("London", "London, England, United Kingdom")], "Remote", None),
        ("Remote", [("Remote", "Austin, Texas, United States")], "Remote", None),
        ("EMEA", [NOVATO], "EMEA", None),
        ("Flexible", [("London", "London, England, United Kingdom")], "Flexible", None),
        ("Home Office", [("London", "London, England, United Kingdom")], "Home Office", None),
        ("SF, CA • Reno, NV; SF, CA", [], "SF, CA; Reno, NV", None),
        ("San Francisco, CA | New York City, NY", [], "San Francisco, CA | New York City, NY", None),  # reads fine
        # a city whose name is clear alone stays as the employer wrote it
        ("Toronto", [("Toronto", "Toronto, Ontario, Canada")], "Toronto", None),
    ],
)
def test_greenhouse_place_and_country(feed_http, where, offices, location, country):
    feed_http[GH] = {"jobs": [_gh(where, offices)]}
    (x,) = greenhouse.fetch("figma")
    assert x.location == (offices[0][1] if location is None else location)
    assert x.hints.get("country") == country


def test_greenhouse_long_list_of_places_keeps_the_us(feed_http):
    cities = ["London", "Paris", "Berlin", "Madrid", "Dublin", "Lisbon", "Warsaw", "Toronto", "Sydney", "Austin"]
    offices = [
        (c, f"{c}, {'Some Very Long Region Name ' * 2}, {'United States' if c == 'Austin' else 'Canada'}")
        for c in cities
    ]
    feed_http[GH] = {"jobs": [_gh("; ".join(cities), offices)]}
    (x,) = greenhouse.fetch("figma")
    assert x.location == "; ".join(cities)  # every place by its short name, not a few by their full address
    feed_http[GH] = {"jobs": [_gh("; ".join([f"Town {i}, Ontario, Canada" for i in range(30)] + ["Austin, TX"]), [])]}
    (x,) = greenhouse.fetch("figma")
    assert len(x.location) <= 500 and x.location.endswith("Canada") and "Austin" not in x.location
    assert x.hints["country"] == "US, CA"  # the cut lost Austin, so the hint has it


@pytest.mark.parametrize("odd", [{"offices": 5}, {"offices": {"a": 1}}, {"location": "Austin"}, {"location": ["x"]}])
def test_greenhouse_odd_types_dont_stop_the_board(feed_http, odd):
    feed_http[GH] = {"jobs": [_gh("Austin, TX", []) | odd, _gh("Austin, TX", [])]}
    assert len(greenhouse.fetch("figma")) == 2


def test_greenhouse_country_field(feed_http):
    def country(where: str, name: str, value, **more) -> str | None:
        """The country hint of a posting with one custom field."""
        feed_http[GH] = {"jobs": [_gh(where, [NOVATO], metadata=[{"name": name, "value": value}], **more)]}
        return greenhouse.fetch("figma")[0].hints.get("country")

    assert country("Remote", "Country", "United States of America") == "United States of America"
    assert country("Remote", "Job Country", ["US", "Canada"]) == "US, Canada"
    assert country("Remote", "Country Manager", "Canada") is None
    assert country("Remote", "Country", "See posting") is None
    # Anaplan's field says Canada on a job its posting puts in Minneapolis: the posting's location wins
    assert country("Minneapolis, United States", "Country", "Canada") is None
    assert country("Hybrid", "Workplace", "Remote") is None
    assert country("Hybrid", "Team", "Ops") == "United States"
    assert country("Hybrid", "Team", "Ops", title="Analyst (Remote)") is None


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


@pytest.mark.parametrize(
    "country,main,others,location,hint",
    [
        ("US", "Remote", [], "Remote, United States", "US"),
        ("US", "Austin, TX", ["Austin, TX", "Novi, MI"], "Austin, TX; Novi, MI", "US"),
        # `country` is the main place's: the other places' countries are added
        ("GB", "London", ["London", "New York, NY"], "London; New York, NY", "GB, US"),
        ("US", "Portland, Oregon", ["Vancouver, Canada"], "Portland, Oregon; Vancouver, Canada", "US, CA"),
        ("IT", "Pavia", ["Pavia", "Lab 2"], "Pavia; Lab 2", "IT"),
        ("US", "Remote - EMEA", [], "Remote - EMEA", "US"),  # an area isn't "EMEA, United States"
        (None, "California", ["California"], "California", None),
        ("US", None, None, "", "US"),
    ],
)
def test_lever_country_and_places(feed_http, load_fixture, country, main, others, location, hint):
    import json

    row = json.loads(load_fixture("lever.json"))[0]
    feed_http[LEVER] = [row | {"country": country, "categories": {"location": main, "allLocations": others}}]
    (x,) = lever.fetch("palantir")
    assert (x.location, x.hints.get("country")) == (location, hint)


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
    assert nyc.location == "New York, NY (HQ); San Francisco, CA; Remote (US)"
    assert "salary" not in stockholm.hints
    assert london.ats == "ashby" and london.company == "ramp" and london.description


def _at(label: str | None, city: str | None = None, region: str | None = None, country: str | None = None) -> dict:
    """An Ashby place: its label and postal address."""
    postal = {"addressLocality": city, "addressRegion": region, "addressCountry": country}
    return {"location": label, "address": {"postalAddress": postal}}


DUBLIN = _at("Dublin", "Dublin", "California ", "United States")


@pytest.mark.parametrize(
    "places,location,country",
    [
        ([DUBLIN], "Dublin, California, United States", "United States"),
        ([_at("Boston", "Boston", "England", "United Kingdom")], "Boston, England, United Kingdom", "United Kingdom"),
        # a city whose name is clear alone stays as the employer wrote it
        ([_at("London", "London", "London", "United Kingdom")], "London", "United Kingdom"),
        ([_at("San Francisco", "San Francisco", "California", "United States")], "San Francisco", "United States"),
        ([_at("London Office", "London", None, "United Kingdom")], "London Office, United Kingdom", "United Kingdom"),
        ([_at("Remote", "San Francisco", "California", "United States")], "Remote, United States", "United States"),
        ([_at("Remote US", "San Francisco", "California", "United States")], "Remote US", "United States"),
        ([_at("Remote - European Union", "", "", "European Union")], "Remote - European Union", "European Union"),
        ([_at("Remote - Europe", "Berlin", None, "Germany")], "Remote - Europe", "Germany"),
        ([_at("Washington, D.C.", "Arlington", "Virginia", "United States")], "Washington, D.C.", "United States"),
        ([_at("Argentina", "Buenos Aires", "Argentina", "Argentina")], "Argentina", "Argentina"),
        # every place's country counts, once each, with the US first
        (
            [_at("Stuttgart", None, None, "Germany"), _at("Remote (US)", None, None, "USA"), DUBLIN],
            "Stuttgart; Remote (US); Dublin, California, United States",
            "USA, Germany",
        ),
        ([{"location": "Remote", "address": None}, "junk"], "Remote", None),
        ([{"location": None}], "", None),
    ],
)
def test_ashby_places_and_countries(feed_http, places, location, country):
    row = {"id": "a", "title": "Nurse", "jobUrl": "https://jobs.ashbyhq.com/ramp/a", "secondaryLocations": places[1:]}
    feed_http[ASHBY] = {"jobs": [row | places[0]]}
    (x,) = ashby.fetch("ramp")
    assert (x.location, x.hints.get("country")) == (location, country)


def test_ashby_long_place_list_is_cut_between_places(feed_http):
    many = [_at(f"Town {i}", f"Town {i}", "Ohio", "United States") for i in range(40)]
    row = {"id": "a", "title": "Nurse", "jobUrl": "https://jobs.ashbyhq.com/ramp/a", "secondaryLocations": many[1:]}
    feed_http[ASHBY] = {"jobs": [row | many[0]]}
    (x,) = ashby.fetch("ramp")
    assert len(x.location) <= 500 and all(p.endswith(", Ohio, United States") for p in x.location.split("; "))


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
    feed_http[ASHBY] = {"jobs": [good | {"secondaryLocations": 5}, good | {"id": "b", "secondaryLocations": {"a": 1}}]}
    assert len(ashby.fetch("ramp")) == 2  # an odd field doesn't stop the board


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
