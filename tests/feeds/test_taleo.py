"""Taleo career sections, from a recorded search page and posting page (HDR's external section)."""

from __future__ import annotations

import json
from datetime import date

import pytest

from appa.feeds import FeedOptions, Listing
from appa.feeds.boards import taleo

SLUG = "hdr:ex"
SEARCH_PAGE = "https://hdr.taleo.net/careersection/ex/jobsearch.ftl"
API = "https://hdr.taleo.net/careersection/rest/jobboard/searchjobs"
PAGE_HTML = (
    "<html><head><title>Job Search</title><title>Job Search | HDR</title></head><body><script>"
    "queryString: 'lang=en&amp;portal=101430233', portalNo: '101430233'</script></body></html>"
)


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(taleo.time, "sleep", lambda s: None)


def _search(load_fixture, total: int = 5) -> dict:
    """The recorded search reply with its total set (the recording says 706)."""
    data = json.loads(load_fixture("taleo.json"))
    data["pagingData"]["totalCount"] = total
    return data


def _row(i: int) -> dict:
    return {
        "jobId": str(9000 + i),
        "contestNo": str(100000 + i),
        "linkedColumn": 0,
        "locationsColumns": [1],
        "column": [f"Software Engineer {i}", '["United States-Illinois-Chicago"]', "10/26/2026"],
    }


def test_parses_fixture_with_us_filter(feed_http, load_fixture):
    feed_http[SEARCH_PAGE] = PAGE_HTML
    feed_http[("POST", API)] = _search(load_fixture)
    out = taleo.fetch(SLUG, FeedOptions(queries=("software engineer",)))
    assert len(out) == 5
    first = out[0]
    assert first.company == "HDR"
    assert first.title == "Electrical Engineer - Battery Energy Storage System (BESS)"
    assert first.url == "https://hdr.taleo.net/careersection/ex/jobdetail.ftl?job=197089&lang=en"
    assert first.ats == "taleo" and first.ats_job_id == "197089" and first.source_ref == "792722"
    assert first.location == "Multiple Locations" and first.posted_at == date(2026, 10, 15)
    assert first.hints == {"country": "United States"}
    assert out[3].location == "Los Angeles, California, United States"
    assert out[2].title == "Control Systems Engineer"
    probe, page = (json.loads(c.content) for c in feed_http.calls[1:3])
    assert probe["filterSelectionParam"]["searchFilterSelections"] == []
    assert page["filterSelectionParam"]["searchFilterSelections"] == [
        {"id": "LOCATION", "selectedValues": ["1460483283"]}
    ]
    assert page["fieldData"]["fields"]["KEYWORD"] == "software engineer" and page["pageNo"] == 1
    req = feed_http.calls[2]
    assert req.url.params["portal"] == "101430233" and req.headers["tz"] == "GMT-04:00"
    assert len(feed_http.calls) == 3  # page, probe, one search page (total reached)


def test_no_filter_without_us_only(feed_http, load_fixture):
    feed_http[SEARCH_PAGE] = PAGE_HTML
    feed_http[("POST", API)] = _search(load_fixture)
    out = taleo.fetch(SLUG, FeedOptions(queries=("swe",), us_only=False))
    assert len(feed_http.calls) == 2
    assert json.loads(feed_http.calls[1].content)["filterSelectionParam"]["searchFilterSelections"] == []
    assert out[0].hints == {}  # "Multiple Locations"
    assert out[3].hints == {"country": "United States"}  # the place says so


def _places_reply(level: str, texts: list[str], *places: str) -> dict:
    """A search reply whose location facet starts with this level, one row per place."""
    facet = {
        "id": "LOCATION",
        "facetValueResults": [{"id": str(i), "text": t, "level": 1} for i, t in enumerate(texts)],
        "levelList": [{"level": 1, "name": level}, {"level": 2, "name": "City"}],
    }
    rows = [{**_row(i), "column": [f"SWE {i}", json.dumps([p]), ""]} for i, p in enumerate(places)]
    paging = {"pageSize": 25, "totalCount": len(rows)}
    return {"requisitionList": rows, "facetResults": [facet], "pagingData": paging}


def test_reads_the_country_a_place_starts_with(feed_http):
    # Places as Textron writes them; its facet's first level is "Country"
    feed_http[SEARCH_PAGE] = PAGE_HTML
    feed_http[("POST", API)] = _places_reply(
        "Country",
        ["United States", "Canada", "China", "Germany", "Great Britain", "Guinea", "Guinea-Bissau"],
        "US-Texas-Fort Worth",
        "US-Arizona",
        "US-North Carolina-Winston-Salem",
        "CA-Quebec-Mirabel",  # Canada, not California
        "China-CN-Guangzhou CVS",
        "Great Britain-England-Ipswich",
        "Germany-Baden-Württemberg-Stuttgart",
        "Guinea-Bissau-Bissau",
        "SK-Bratislava",
        "Multiple Locations",
        "Virtual-Office",
    )
    out = taleo.fetch(SLUG, FeedOptions(queries=("",), us_only=False))
    assert [(x.location, x.hints.get("country")) for x in out] == [
        ("Fort Worth, Texas, United States", "United States"),
        ("Arizona, United States", "United States"),
        ("Winston-Salem, North Carolina, United States", "United States"),
        ("Mirabel, Quebec, Canada", "Canada"),
        ("Guangzhou CVS, CN, China", "China"),
        ("Ipswich, England, Great Britain", "Great Britain"),
        ("Baden-Württemberg-Stuttgart, Germany", "Germany"),
        ("Bissau, Guinea-Bissau", "Guinea-Bissau"),
        ("Bratislava, SK", "SK"),
        ("Multiple Locations", None),
        ("Virtual-Office", None),
    ]


def test_places_that_start_with_a_state_name_no_country(feed_http):
    feed_http[SEARCH_PAGE] = PAGE_HTML
    places = ("New Jersey-Monmouth-West Long Branch", "GA-Fulton-Atlanta")
    feed_http[("POST", API)] = _places_reply("State", ["New Jersey", "Georgia"], *places)
    out = taleo.fetch(SLUG, FeedOptions(queries=("",)))
    assert [(x.location, x.hints) for x in out] == [(p, {}) for p in places]


@pytest.mark.parametrize("facets", [5, [None], [{"id": "LOCATION", "levelList": 5}], [{"id": "LOCATION"}]])
def test_an_odd_location_facet_names_no_country(facets):
    assert taleo._country_names({"facetResults": facets}) == set()


def test_us_filter_keeps_the_rows_other_countries(feed_http):
    feed_http[SEARCH_PAGE] = PAGE_HTML
    data = _places_reply("Country", ["United States", "Canada"], "x")
    data["requisitionList"][0]["column"][1] = '["Canada-Ontario-Toronto", "United States-New York-New York"]'
    data["requisitionList"].append({**_row(5), "column": ["SWE", '["Canada-Ontario-Toronto"]', ""]})
    feed_http[("POST", API)] = data
    out = taleo.fetch(SLUG, FeedOptions(queries=("",)))
    assert out[0].location == "Toronto, Ontario, Canada; New York, New York, United States"
    assert [x.hints["country"] for x in out] == ["Canada, United States"] * 2


def test_since_filters_old_postings(feed_http, load_fixture):
    feed_http[SEARCH_PAGE] = PAGE_HTML
    feed_http[("POST", API)] = _search(load_fixture)
    out = taleo.fetch(SLUG, FeedOptions(queries=("swe",), us_only=False, since=date(2026, 10, 14)))
    assert [x.ats_job_id for x in out] == ["197089", "196958"]


def test_pagination_stops_and_caps(feed_http):
    feed_http[SEARCH_PAGE] = PAGE_HTML
    feed_http[("POST", API)] = {
        "requisitionList": [_row(i) for i in range(25)],
        "pagingData": {"currentPageNo": 1, "pageSize": 25, "totalCount": 500},
    }
    out = taleo.fetch(SLUG, FeedOptions(queries=("a", "b"), us_only=False))
    assert len(out) == 25 and out[0].posted_at == date(2026, 10, 26)
    assert [json.loads(c.content)["pageNo"] for c in feed_http.calls[1:]] == [1, 2, 1, 2]  # repeat page: stop
    out = taleo.fetch(SLUG, FeedOptions(queries=("a",), us_only=False, max_results=5))
    assert len(out) == 5


def test_stops_on_empty_page(feed_http):
    feed_http[SEARCH_PAGE] = PAGE_HTML
    feed_http[("POST", API)] = {"requisitionList": [], "pagingData": {"pageSize": 25, "totalCount": 500}}
    assert taleo.fetch(SLUG, FeedOptions(queries=("a",), us_only=False)) == []
    assert len(feed_http.calls) == 2


def test_malformed_rows_skipped(feed_http):
    feed_http[SEARCH_PAGE] = PAGE_HTML
    bad = [
        {"contestNo": "../x", "column": ["T", "[]", ""]},
        {"contestNo": "1", "column": ["", "[]", ""]},
        {"contestNo": "2", "column": "nope"},
        {"contestNo": "3", "column": ["T"], "linkedColumn": 5},
        "junk",
        {"contestNo": "4", "column": ["Ok", "not json", "garbage"], "linkedColumn": 0, "locationsColumns": [1]},
    ]
    feed_http[("POST", API)] = {"requisitionList": bad, "pagingData": {"pageSize": 25, "totalCount": 6}}
    out = taleo.fetch(SLUG, FeedOptions(queries=("a",), us_only=False))
    assert [(x.ats_job_id, x.location, x.posted_at) for x in out] == [("4", "not json", None)]


def test_sign_in_section_raises(feed_http):
    feed_http[SEARCH_PAGE] = "<html><title>Sign On</title><input name='portal' value='' /></html>"
    with pytest.raises(RuntimeError, match="no public job search"):
        taleo.fetch(SLUG)


def test_describe_reads_posting_page(feed_http, load_fixture):
    feed_http["https://hdr.taleo.net/careersection/ex/jobdetail.ftl"] = load_fixture("taleo_detail.html")
    feed_http[SEARCH_PAGE] = PAGE_HTML
    feed_http[("POST", API)] = _search(load_fixture)
    first = taleo.fetch(SLUG, FeedOptions(queries=("swe",), us_only=False))[0]
    text = taleo.describe(first)
    assert text.startswith("At HDR, our employee-owners")
    assert "Required Qualifications" in text and "comprehensive benefits package" in text
    assert "<span" not in text and "%3C" not in text and "United States-Ohio-Columbus" not in text
    assert feed_http.calls[-1].url.params["job"] == "197089"


def _listing(location: str = "Multiple Locations") -> Listing:
    """An HDR posting as the search lists it."""
    url = "https://hdr.taleo.net/careersection/ex/jobdetail.ftl?job=194325&lang=en"
    return Listing(company="HDR", title="Construction Inspector 2", url=url, location=location)


def _state(**fields: str) -> str:
    """A posting page with these fields in its page state, named by its script as real pages are."""
    names = ["no", "title", "description", *fields]
    values = ["rdPager!%24!1", "SWE", "!*!%3Cp%3EBuild.%3C/p%3E", *fields.values(), "false!%24!ftlerrors"]
    hlid = ",".join(f"'reqlistitem.{n}'" for n in [*names, "displayreferfriendaction"])
    state = "!|!".join(["ftlx0", "ftlUtil_resetPage", "descRequisition", *values])
    return f'<script>_hlid: [{hlid}],</script><input id="initialHistory" value="{state}" />'


def test_detail_reads_every_place(feed_http, load_fixture):
    feed_http["https://hdr.taleo.net/careersection/ex/jobdetail.ftl"] = load_fixture("taleo_detail_places.html")
    d = taleo.detail(_listing())
    assert len(feed_http.calls) == 1
    assert d.location == (
        "Irvine, California, United States; Long Beach, California, United States; Riverside, California, United States"
    )
    assert d.hints == {"country": "United States", "employment_type": "full_time"}
    assert d.text.startswith("At HDR, our employee-owners") and d.text == taleo.describe(_listing())
    assert taleo.detail(_listing(d.location)).location == ""
    assert taleo.BOARD.detail is taleo.detail


@pytest.mark.parametrize(
    "fields,location,hints",
    [
        (  # one U.S. place shows the section writes the country first, so "CA" is Canada
            {"primarylocation": "CA-Quebec-Mirabel", "otherlocations": "US-Texas-Fort Worth, US-Kansas-Wichita"},
            "Mirabel, Quebec, Canada; Fort Worth, Texas, United States; Wichita, Kansas, United States",
            {"country": "Canada, United States"},
        ),
        (
            {"primarylocation": "US-District of Columbia-Washington, D.C.", "jobtype": "Internship / Co-Op"},
            "Washington, D.C., District of Columbia, United States",
            {"country": "United States", "employment_type": "internship"},
        ),
        (
            {"primarylocation": "US-Texas-Austin", "otherlocations": "US-DC-Washington, D.C., US-Iowa-Ames"},
            "Austin, Texas, United States; Washington, D.C., DC, United States; Ames, Iowa, United States",
            {"country": "United States"},
        ),
        (  # Ross Stores: the first part is a state and no country is stated
            {
                "primarylocation": "New Jersey-Monmouth-West Long Branch-West Long Branch NJ",
                "sitecity": "West Long Branch",
                "jobschedule": "Part-time",
            },
            "West Long Branch, New Jersey",
            {"employment_type": "part_time"},
        ),
        ({"primarylocation": "GA-Fulton-Atlanta"}, "GA-Fulton-Atlanta", {}),
        ({"primarylocation": ""}, "", {}),
    ],
)
def test_detail_places(feed_http, fields, location, hints):
    feed_http["https://hdr.taleo.net/careersection/ex/jobdetail.ftl"] = _state(**fields)
    d = taleo.detail(_listing())
    assert (d.location, d.hints) == (location, hints)
    assert d.text.startswith("Build.")


def test_detail_without_field_names_gives_the_text_alone(feed_http, load_fixture):
    feed_http["https://hdr.taleo.net/careersection/ex/jobdetail.ftl"] = load_fixture("taleo_detail.html")
    d = taleo.detail(_listing())
    assert d.text and d.hints == {} and d.location == ""


def test_board_of():
    assert taleo.board_of("https://hdr.taleo.net/careersection/ex/jobsearch.ftl?lang=en") == "hdr:ex"
    assert taleo.board_of("https://hdr.taleo.net/careersection/ex/jobdetail.ftl?job=195223&lang=en") == "hdr:ex"
    assert taleo.board_of("https://fa009.taleo.net/careersection/ex/jobdetail.ftl") == "fa009:ex"
    assert taleo.board_of("https://textron.taleo.net/careersection/textron/moresearch.ftl") == "textron:textron"
    assert (
        taleo.board_of("https://TI.taleo.net/careersection/ti_ex_standard/jobdetail.ftl?job=2200029Z")
        == "ti:ti_ex_standard"
    )
    for bad in (
        "https://hdr.taleo.net.evil.com/careersection/ex/jobsearch.ftl",
        "https://eviltaleo.net/careersection/ex/jobsearch.ftl",
        "https://a.b.taleo.net/careersection/ex/jobsearch.ftl",
        "https://taleo.net/careersection/ex/jobsearch.ftl",
        "https://hdr.taleo.net/careersection/rest/jobboard/searchjobs",
        "https://dasstateoh.taleo.net/careersection/jobdetail.ftl?job=145927",
        "https://hdr.taleo.net/careersection/ex/other.ftl",
        "https://tbe.taleo.net/careersection/ex/jobsearch.ftl",
        "https://www.hdrinc.com/careers",
        "ftp://hdr.taleo.net/careersection/ex/jobsearch.ftl",
        "",
        "nope",
    ):
        assert taleo.board_of(bad) is None, bad


def test_slug_validation():
    assert taleo.parse_slug("HDR:ex") == ("hdr", "ex")
    for bad in ("../x", "a/b", "evil.com#", "hdr", "hdr:ex:x", "hdr:../x", "hdr:a/b", "evil.com#:ex", "hdr:", ":ex"):
        with pytest.raises(ValueError):
            taleo.parse_slug(bad)
    with pytest.raises(ValueError):
        taleo.fetch("../x")


def test_describe_rejects_other_links():
    with pytest.raises(ValueError):
        taleo.describe(Listing(company="X", title="Y", url="https://evil.com/careersection/ex/jobdetail.ftl?job=1"))
