"""Oracle Taleo Enterprise career sections (https://{tenant}.taleo.net/careersection/{section}/...), through
the public JSON search the section's own page uses: POST /careersection/rest/jobboard/searchjobs, no login.

A board slug is "tenant:section" (e.g. hdr:ex; some tenants live on shared hosts like fa009). The search
needs the section's numeric portal id, which appa reads from the section's jobsearch.ftl page (along with
the company name from its title). Sections that need sign-in, or old ones without the faceted search, have
no portal id and raise. Rows are positional columns (title, locations as a JSON string, posted date); they
carry no description, so detail() reads it from the posting page. Applying needs a Taleo account.

Places are written widest first: "United States-California-Irvine", "CA-Quebec-Mirabel". The search's location
facet names its levels; when the first is "Country", the first part of a place is the job's country and the
place is shown as "Irvine, California, United States". Ross Stores' places start with a state and its rows have
no place at all. A job in several places is listed as "Multiple Locations"; its page names them all.
"""

from __future__ import annotations

import html
import json
import re
import time
from collections.abc import Collection
from datetime import date, datetime
from urllib.parse import parse_qs, quote, unquote, urlparse

from appa.feeds import BoardFeed, Detail, FeedOptions, Listing, register_board
from appa.sources.http import get_text, post_json
from appa.sources.text import html_to_text, mark_hidden

MAX_PAGES = 40  # per query (25 rows a page)
PAUSE = 0.5  # seconds between requests
MAX_DESC = 100_000
MAX_LOCATION = 500  # what a Listing's location holds
HEADERS = {"Content-Type": "application/json", "tz": "GMT-04:00"}
PAGES = ("jobsearch.ftl", "jobdetail.ftl", "moresearch.ftl")
NOT_TENANTS = ("www", "tbe")  # tbe.taleo.net is Taleo Business Edition, a different product
US_NAMES = ("united states", "united states of america", "usa", "us")
DATE_FORMATS = ("%b %d, %Y", "%B %d, %Y", "%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%b-%Y", "%b %d %Y")

# Country codes sections write instead of the name. Many are also U.S. state codes ("CA-Quebec-Mirabel"), so the
# name is used; any other code is passed on as it is.
CODES = {
    "US": "United States", "CA": "Canada", "MX": "Mexico", "GB": "United Kingdom", "UK": "United Kingdom",
    "DE": "Germany", "FR": "France", "IN": "India", "CN": "China", "JP": "Japan", "AU": "Australia",
    "BR": "Brazil", "CO": "Colombia", "AR": "Argentina", "IL": "Israel", "ID": "Indonesia", "MA": "Morocco",
    "PA": "Panama", "AL": "Albania", "GA": "Gabon", "MD": "Moldova", "ME": "Montenegro", "MT": "Malta",
}  # fmt: skip

_TENANT = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_SECTION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_JOB = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_PORTAL = re.compile(r"portal(?:=|No:\s*')(\d{1,20})")
_TITLE = re.compile(r"<title>([^<]{0,300})</title>", re.I)
_HISTORY = re.compile(r'id="initialHistory"\s+value="([^"]*)"')
_FIELD_NAMES = re.compile(r"_hlid:\s*\[([^\]]*)\]")  # the posting page's names for the values in initialHistory
_NEXT_PLACE = re.compile(r",\s+(?=[^,-]+-)")  # between places: "Washington, D.C." has no "-" after its comma
_GENERIC = re.compile(
    r"\b(?:job search|basic search|advanced search|search jobs|job description|find a career|"
    r"career section|careers?|jobs|taleo|sign in|home)\b",
    re.I,
)
_SHARED_HOST = re.compile(r"^[a-z]{2}\d{3}$")  # fa009, aa010...


def parse_slug(slug: str) -> tuple[str, str]:
    """(tenant, section) from a "tenant:section" slug; ValueError if either part is malformed."""
    parts = (slug or "").split(":")
    if len(parts) != 2:
        raise ValueError(f"bad Taleo slug {slug!r}: expected tenant:section")
    tenant, section = parts[0].lower(), parts[1]
    if not (_TENANT.match(tenant) and _SECTION.match(section)) or tenant in NOT_TENANTS:
        raise ValueError(f"bad Taleo slug {slug!r}")
    return tenant, section


def _base(tenant: str) -> str:
    """The tenant's origin, built only from a validated label under taleo.net."""
    return f"https://{tenant}.taleo.net"


def _section_url(tenant: str, section: str, page: str) -> str:
    """A page of the career section (jobsearch.ftl, jobdetail.ftl...)."""
    return f"{_base(tenant)}/careersection/{quote(section, safe='')}/{page}"


def _parts(url: str) -> tuple[str, str, str, dict] | None:
    """(tenant, section, page, query) of a Taleo career-section link, or None if it isn't one."""
    try:
        p = urlparse((url or "").strip())
    except ValueError:
        return None
    if p.scheme not in ("http", "https"):
        return None
    host = (p.hostname or "").lower().rstrip(".")
    labels = host.split(".")
    if len(labels) != 3 or labels[1:] != ["taleo", "net"]:
        return None
    tenant = labels[0]
    segs = [s for s in p.path.split("/") if s]
    if len(segs) != 3 or segs[0] != "careersection" or segs[2].lower() not in PAGES:
        return None
    section = segs[1]
    if not (_TENANT.match(tenant) and _SECTION.match(section)) or tenant in NOT_TENANTS or section == "rest":
        return None
    return tenant, section, segs[2].lower(), parse_qs(p.query)


def board_of(url: str) -> str | None:
    """The "tenant:section" slug of a Taleo career-section link, or None for any other link."""
    got = _parts(url)
    return f"{got[0]}:{got[1]}" if got else None


def _company(title: str, tenant: str) -> str:
    """The company name from the section's page title, else from the tenant."""
    for part in re.split(r"\s[|\-–—:]\s|\|", _GENERIC.sub(" ", html.unescape(title))):
        part = " ".join(part.split()).strip(" -|–—:,")
        if len(part) > 1:
            return part[:300]
    return f"{tenant}.taleo.net" if _SHARED_HOST.match(tenant) else tenant.replace("-", " ").title()


def _portal(tenant: str, section: str) -> tuple[str, str]:
    """(portal id, company) from the section's search page; RuntimeError when it has no public search."""
    page, _ = get_text(_section_url(tenant, section, "jobsearch.ftl"), params={"lang": "en"})
    m = _PORTAL.search(page)
    if not m:
        raise RuntimeError(f"taleo section {tenant}:{section} has no public job search (sign-in or legacy)")
    t = _TITLE.findall(page)
    return m.group(1), _company(t[-1] if t else "", tenant)


def _body(query: str, page: int, filters: list) -> dict:
    """The search body the career section's own page sends."""
    return {
        "multilineEnabled": False,
        "sortingSelection": {"sortBySelectionParam": "3", "ascendingSortingOrder": "false"},
        "fieldData": {"fields": {"KEYWORD": query, "LOCATION": ""}, "valid": True},
        "filterSelectionParam": {"searchFilterSelections": filters},
        "advancedSearchFiltersSelectionParam": {"searchFilterSelections": []},
        "pageNo": page,
    }


def _search(tenant: str, portal: str, body: dict) -> dict:
    """One search page (paced)."""
    time.sleep(PAUSE)
    data = post_json(
        f"{_base(tenant)}/careersection/rest/jobboard/searchjobs",
        body,
        params={"lang": "en", "portal": portal},
        headers=HEADERS,
    )
    if not isinstance(data, dict):
        return {}
    if data.get("careerSectionUnAvailable") is True:
        raise RuntimeError(f"taleo career section on {tenant} is unavailable")
    return data


def _us_filter(data: dict) -> list:
    """The section's own "United States" location filter from a search's facets, or [] when it has none."""
    for f in data.get("facetResults") or []:
        if not isinstance(f, dict) or f.get("id") != "LOCATION":
            continue
        for v in f.get("facetValueResults") or []:
            if isinstance(v, dict) and str(v.get("text") or "").strip().lower() in US_NAMES and v.get("id"):
                return [{"id": "LOCATION", "selectedValues": [str(v["id"])]}]
    return []


def _date(text: str) -> date | None:
    """A posted date in one of Taleo's display formats, or None."""
    t = " ".join(str(text or "").split())
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    return None


def _country_names(data: dict) -> set[str]:
    """The countries in a search's location facet, lower case. Empty when the section's places don't start with
    a country (the facet names its levels: "Country", "State/Province", "City")."""

    def rows(x: dict, key: str) -> list[dict]:
        """The objects in a list field."""
        return [r for r in x[key] if isinstance(r, dict)] if isinstance(x.get(key), list) else []

    for f in rows(data, "facetResults"):
        if f.get("id") != "LOCATION":
            continue
        levels = [x for x in rows(f, "levelList") if x.get("level") == 1]
        if not levels or str(levels[0].get("name") or "").strip().lower() != "country":
            continue
        values = [v for v in rows(f, "facetValueResults") if v.get("level") == 1]
        return {str(v.get("text") or "").strip().lower() for v in values} - {""}
    return set()


def _places(raw: object) -> list[str]:
    """The places in a row's location column (a JSON-encoded list), as the section writes them."""
    try:
        got = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        got = raw
    return [str(x).strip() for x in (got if isinstance(got, list) else [got]) if x and str(x).strip()]


def _read_place(place: str, names: Collection[str], country_first: bool) -> tuple[str, str]:
    """("Irvine, California, United States", "United States") from "United States-California-Irvine"; the place
    unchanged and "" when its first part isn't known to be a country."""
    low = place.lower()
    known = max((n for n in names if low == n or low.startswith(n + "-")), key=len, default="")  # "guinea-bissau"
    head = place[: len(known)] if known else place.split("-", 1)[0].strip()
    if head.lower() in US_NAMES:
        country = "United States"
    elif country_first and (not names or head.lower() in names or re.fullmatch(r"[A-Z]{2}", head)):
        country = CODES.get(head, head)
    else:
        return place, ""
    rest = place[len(head) :].strip(" -")
    if country == "United States" or rest.count("-") < 2:
        state, _, city = rest.partition("-")
        return ", ".join(x.strip() for x in (city, state, country) if x.strip()), country
    return f"{rest}, {country}", country  # "Baden-Württemberg-Stuttgart": can't tell where the state ends


def _read_places(places: list[str], names: Collection[str] = ()) -> tuple[str, str]:
    """(every place, "; " between them; their countries, comma separated). `names` are the section's countries
    when its search says places start with one. Without them (the posting's page doesn't say), one place that
    starts with "United States" shows that the section puts the country first."""
    country_first = bool(names) or any(p.split("-", 1)[0].strip().lower() in US_NAMES for p in places)
    text, countries = "", []
    for place in dict.fromkeys(places):
        shown, country = _read_place(place, names, country_first)
        if country:
            countries.append(country)
        joined = f"{text}; {shown}" if text else shown[:MAX_LOCATION]
        text = joined if len(joined) <= MAX_LOCATION else text  # whole places only
    return text, ", ".join(dict.fromkeys(countries))


def _listing(
    row: object, tenant: str, section: str, company: str, us: bool, names: Collection[str] = ()
) -> Listing | None:
    """A Listing from one search row, or None if it's malformed. `us` says the search was filtered to the U.S.:
    the filter matches any of a job's places, so the row's own countries are kept beside it."""
    if not isinstance(row, dict) or not isinstance(row.get("column"), list):
        return None
    cols, job = row["column"], str(row.get("contestNo") or "").strip()
    linked = row.get("linkedColumn") if isinstance(row.get("linkedColumn"), int) else 0
    locs = [i for i in row.get("locationsColumns") or [] if isinstance(i, int) and 0 <= i < len(cols)]
    if not (_JOB.match(job) and 0 <= linked < len(cols)):
        return None
    posted = next((d for i, c in enumerate(cols) if i != linked and i not in locs and (d := _date(c))), None)
    location, country = _read_places(_places(cols[locs[0]]), names) if locs else ("", "")
    if us and "United States" not in country.split(", "):
        country = f"{country}, United States" if country else "United States"
    try:
        return Listing(
            company=company,
            title=str(cols[linked] or ""),
            location=location,
            url=f"{_section_url(tenant, section, 'jobdetail.ftl')}?job={quote(job, safe='')}&lang=en",
            posted_at=posted,
            ats="taleo",
            ats_job_id=job,
            source_ref=str(row.get("jobId") or "")[:300] or None,
            hints={"country": country} if country else {},
        )
    except ValueError:
        return None


def fetch(slug: str, opts: FeedOptions | None = None) -> list[Listing]:
    """Open postings on one Taleo career section: one keyword search per opts.queries, capped by opts.max_results."""
    opts = opts or FeedOptions()
    tenant, section = parse_slug(slug)
    portal, company = _portal(tenant, section)
    probe = _search(tenant, portal, _body("", 1, [])) if opts.us_only else {}
    filters, names = _us_filter(probe), _country_names(probe)
    out: list[Listing] = []
    seen: set[str] = set()  # contestNo: the tenant's public requisition number
    for query in opts.queries or ("",):
        qseen: set[str] = set()
        for page in range(1, MAX_PAGES + 1):
            if len(out) >= opts.max_results:
                return out[: opts.max_results]
            data = _search(tenant, portal, _body(query, page, filters))
            rows = data.get("requisitionList")
            if not rows or not isinstance(rows, list):
                break
            names = names | _country_names(data)
            new = 0
            for row in rows:
                x = _listing(row, tenant, section, company, bool(filters), names)
                if x is None or x.ats_job_id in qseen:
                    continue
                qseen.add(x.ats_job_id)
                new += 1
                if x.ats_job_id in seen or (opts.since and x.posted_at and x.posted_at < opts.since):
                    continue
                seen.add(x.ats_job_id)
                out.append(x)
            paging = data.get("pagingData") if isinstance(data.get("pagingData"), dict) else {}
            size, total = paging.get("pageSize"), paging.get("totalCount")
            if not new or not (isinstance(size, int) and isinstance(total, int)) or page * size >= total:
                break
    return out[: opts.max_results]


def _decode(part: str) -> str:
    """One field of Taleo's page-state string: %-encoded, with backslash escapes."""
    return re.sub(r"\\(.)", r"\1", unquote(part))


def _fields(page: str, parts: list[str]) -> dict[str, str]:
    """The posting page's values by name ("primarylocation", "otherlocations", "jobschedule"...). The page state is
    a plain list of values; the page's own script names them in order, starting after "rdPager!$!"."""
    m = _FIELD_NAMES.search(page)
    start = next((i for i, p in enumerate(parts) if p.startswith("rdPager!")), None)
    if not m or start is None:
        return {}
    names = [n.removeprefix("reqlistitem.") for n in re.findall(r"'([^']*)'", m.group(1))]
    out: dict[str, str] = {}
    for name, value in zip(names, parts[start:], strict=False):
        value = " ".join(_decode(value).split())
        if value and not out.get(name):
            out[name] = value
    return out


def _facts(fields: dict[str, str]) -> tuple[str, dict[str, str]]:
    """(every place, hints) from the posting page's fields."""
    places = [fields.get("primarylocation", ""), *_NEXT_PLACE.split(fields.get("otherlocations", ""))]
    places = [p.strip() for p in places if p.strip()]
    location, country = _read_places(places)
    city = fields.get("sitecity", "")
    if city and not country and len(places) == 1 and city in places[0].split("-")[1:]:
        # Ross Stores: "New Jersey-Monmouth-West Long Branch-West Long Branch NJ" with the site's city beside it
        location = f"{city}, {places[0].split('-', 1)[0].strip()}"
    kind = {"full-time": "full_time", "part-time": "part_time"}.get(fields.get("jobschedule", "").lower(), "")
    if re.search(r"\bintern(?:ship)?\b", fields.get("jobtype", ""), re.I):
        kind = "internship"
    return location, {k: v for k, v in (("country", country), ("employment_type", kind)) if v}


def detail(listing: Listing) -> Detail:
    """The posting's text, places and countries, from its jobdetail.ftl page (one request)."""
    got = _parts(listing.url)
    job = (got[3].get("job") or [""])[0] if got else ""
    if not got or got[2] != "jobdetail.ftl" or not _JOB.match(job):
        raise ValueError("not a Taleo posting link")
    tenant, section = got[0], got[1]
    page, _ = get_text(_section_url(tenant, section, "jobdetail.ftl"), params={"job": job, "lang": "en"})
    m = _HISTORY.search(page)
    if not m:
        return Detail()
    parts = html.unescape(m.group(1)).split("!|!")
    location, hints = _facts(_fields(page, parts))
    start = next((i for i, p in enumerate(parts) if p.startswith("!*!")), len(parts))
    chunks = []
    for p in parts[start:]:
        if not p:
            break
        chunks.append(_decode(p.removeprefix("!*!")))
    text = mark_hidden(*html_to_text("\n".join(chunks)))[:MAX_DESC] if chunks else ""
    return Detail(text=text, hints=hints, location="" if location == listing.location else location)


def describe(listing: Listing) -> str:
    """The posting's full text, from its page (see detail)."""
    return detail(listing).text


BOARD = register_board(
    BoardFeed(
        ats="taleo",
        fetch=fetch,
        board_of=board_of,
        describe=describe,
        detail=detail,
        example="hdr:ex",
        public_use="allowed",
        terms="Public use: allowed, "
        "an employer's own board on its ATS: show facts and link to the employer's posting. "
        "Public career-section search (no login); robots.txt is not served. Be polite: paced at 0.5s per "
        "request, at most 40 pages per query. Sections behind sign-in are skipped. Applying needs a Taleo account.",
        hosts=("taleo.net",),
    )
)
