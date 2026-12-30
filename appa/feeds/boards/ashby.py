"""Ashby job boards (jobs.ashbyhq.com/{slug}), through Ashby's public posting API (no key):
GET https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true returns every listed job.

What a Listing gets from that one response:
- posted_at from `publishedAt`;
- the description from `descriptionPlain` (hidden text in `descriptionHtml` flagged);
- the location from the main and secondary places, completed from each one's postal address;
- hints: employment_type from `employmentType`, remote from `workplaceType` (else `isRemote`), salary
  from the compensation summary, country from every place's postal address, category from the department.

The API can't filter by country.
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import quote

from appa.core.ats_urls import parse_url
from appa.feeds import BoardFeed, FeedOptions, Listing, register_board
from appa.sources.http import get_json
from appa.sources.text import html_to_text, mark_hidden
from appa.tags import place

API = "https://api.ashbyhq.com/posting-api/job-board/"
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
MAX_DESC = 100_000
_TYPES = {
    "fulltime": "full_time",
    "parttime": "part_time",
    "intern": "internship",
    "contract": "contract",
    "temporary": "temporary",
}
_WORKPLACE = {"remote": "yes", "hybrid": "hybrid", "onsite": "no"}


def check_slug(slug: str) -> str:
    """The slug if it is a plain Ashby board name; ValueError otherwise."""
    if not isinstance(slug, str) or not SLUG.fullmatch(slug) or ".." in slug:
        raise ValueError(f"not an Ashby board slug: {slug!r}"[:200])
    return slug


def _day(stamp) -> date | None:
    """The date part of an ISO timestamp, or None."""
    try:
        return date.fromisoformat(str(stamp)[:10])
    except ValueError:
        return None


def _places(j: dict) -> list[tuple[str, str, str, str]]:
    """The job's main place, then any secondary ones: (label, city, region, country) of each, "" when unset."""
    out = []
    for x in (j, *(j["secondaryLocations"] if isinstance(j.get("secondaryLocations"), list) else [])):
        if not isinstance(x, dict):
            continue
        address = x.get("address") if isinstance(x.get("address"), dict) else {}
        postal = address.get("postalAddress") if isinstance(address.get("postalAddress"), dict) else {}
        values = (x.get("location"), *(postal.get(k) for k in ("addressLocality", "addressRegion", "addressCountry")))
        out.append(tuple(" ".join(str(v or "").split()) for v in values))
    return out


def _country(j: dict) -> str:
    """Every country the job's addresses name, once each ("USA" and "United States" are the same one). The US
    comes first, so a long list that gets cut can't lose it."""
    named: dict[str, str] = {}
    for *_, country in _places(j):
        if country:
            named.setdefault(place.COUNTRIES.get(country.lower(), country.lower()), country)
    return ", ".join(named[code] for code in sorted(named, key=lambda c: c != "US"))


def _hints(j: dict) -> dict[str, str]:
    """The facts Ashby states about a job, under HINT_KEYS names."""
    kind = _TYPES.get(str(j.get("employmentType") or "").lower(), "")
    remote = _WORKPLACE.get(str(j.get("workplaceType") or "").lower().replace("-", ""), "")
    if not remote and j.get("isRemote") is True:
        remote = "yes"
    comp = j.get("compensation") if isinstance(j.get("compensation"), dict) else {}
    salary = str(comp.get("scrapeableCompensationSalarySummary") or comp.get("compensationTierSummary") or "")
    return {
        "employment_type": kind,
        "level": "intern" if kind == "internship" else "",
        "remote": remote,
        "salary": salary[:200],
        "country": _country(j),
        "category": str(j.get("department") or j.get("team") or ""),
    }


def _named(label: str, city: str, region: str, country: str) -> str:
    """One place as text: the employer's label. A bare city ("Cambridge") gets the region and country of its address
    unless its name alone says as much ("San Francisco"): a job's text shouldn't change for nothing. A label that
    doesn't say which country it's in ("Remote", "London Office") gets the country, unless it names an area ("Remote -
    Europe"). The address's city is left out otherwise: a "Remote US" job often has the head office's."""
    if not label or label.lower() == city.lower():
        full = ", ".join(dict.fromkeys(x for x in (city, region, country) if x))
        return label if label and place.places(label, country) == place.places(full, country) else full
    if not country or place.AREA_WORDS.search(label) or re.search(rf"\b{re.escape(country)}\b", label, re.I):
        return label
    return label if place.places(label, "") else f"{label}, {country}"


def _location(j: dict) -> str:
    """The job's main place followed by any secondary ones (whole places only, when the list is very long)."""
    text = "; ".join(dict.fromkeys(x for p in _places(j) if (x := _named(*p))))
    return text if len(text) <= 500 else text[:500].rsplit("; ", 1)[0]


def _listing(j: dict, slug: str) -> Listing | None:
    """One posting as a Listing, or None when it is unlisted or has no id, title or http(s) link."""
    if not isinstance(j, dict) or not j.get("id") or not j.get("isListed", True):
        return None
    url = str(j.get("jobUrl") or "")
    if not url.lower().startswith(("http://", "https://")) or not str(j.get("title") or "").strip():
        return None
    _, hidden = html_to_text(str(j.get("descriptionHtml") or ""))
    jid = str(j["id"])
    try:
        return Listing(
            company=slug,
            title=str(j["title"]),
            url=url,
            location=_location(j),
            posted_at=_day(j.get("publishedAt")),
            description=mark_hidden(str(j.get("descriptionPlain") or ""), hidden)[:MAX_DESC],
            ats="ashby",
            ats_job_id=jid,
            source_ref=jid,
            hints=_hints(j),
        )
    except ValueError:
        return None


def fetch(slug: str, opts: FeedOptions | None = None) -> list[Listing]:
    """Every listed posting on this company's Ashby board, with descriptions, dates and facts."""
    opts = opts or FeedOptions()
    data = get_json(API + quote(check_slug(slug), safe=""), {"includeCompensation": "true"})
    out: list[Listing] = []
    for j in (data.get("jobs") or []) if isinstance(data, dict) else []:
        x = _listing(j, slug)
        if x is None or (opts.since and x.posted_at and x.posted_at < opts.since):
            continue
        out.append(x)
        if len(out) >= opts.max_results:
            break
    return out


def board_of(url: str) -> str | None:
    """The Ashby board slug in a link, if it is an Ashby link."""
    ref = parse_url(url)
    if not (ref and ref.ats == "ashby" and ref.slug):
        return None
    try:
        return check_slug(ref.slug)
    except ValueError:
        return None


BOARD = register_board(
    BoardFeed(
        ats="ashby",
        fetch=fetch,
        board_of=board_of,
        example="ramp",
        public_use="allowed",
        terms="Public use: allowed, an employer's own board on its ATS: show facts and link to the employer's "
        "posting. Ashby's public posting API (no key), documented for building careers pages; one request per "
        "board.",
        hosts=("api.ashbyhq.com",),
    )
)
