"""Greenhouse job boards, US and EU hosted (job-boards[.eu].greenhouse.io/{slug}), through the public Job
Board API: GET https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true (no key; one response
holds the whole board, EU boards included).

What a Listing gets from that one response:
- posted_at from `first_published` (when the job first went live), not `updated_at` (any later edit);
- the description from `content` (HTML, entity-escaped), with hidden text flagged;
- the location from `location.name`, the only place Greenhouse itself states; a bare city or office name
  gets the address of the office it names;
- hints from `metadata`, the board's custom fields, when they name an employment type, workplace or pay
  range, and the first department as the category;
- the country hint only when the location names no country: a custom "Country" field, else the country of
  the job's offices (see _country). The posting's own page states no more than the API does.

The API can't filter by country.

board_of matches exact Greenhouse hosts only (no substrings), knows the EU hosts and embed links
(`/embed/job_board?for={slug}`), and ignores non-board paths (static, assets, embed...).
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import parse_qs, quote, urlsplit

from appa.feeds import BoardFeed, FeedOptions, Listing, register_board
from appa.sources.http import get_json
from appa.sources.text import html_to_text, mark_hidden
from appa.tags import place

API = "https://boards-api.greenhouse.io/v1/boards/"
HOSTS = {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"}
EMBEDS = {"job_board", "job_app"}  # /embed/job_board?for=slug and /embed/job_app?for=slug&token=id
NOT_BOARDS = {"embed", "static", "assets", "favicon.ico", "robots.txt", "sitemap.xml", "api", "v1"}
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
MAX_DESC = 100_000
_TYPES = {
    "full time": "full_time",
    "full-time": "full_time",
    "fulltime": "full_time",
    "part time": "part_time",
    "part-time": "part_time",
    "intern": "internship",
    "internship": "internship",
    "co-op": "internship",
    "contract": "contract",
    "contractor": "contract",
    "temporary": "temporary",
    "temp": "temporary",
    "seasonal": "temporary",
}
_REMOTE = {
    "remote": "yes",
    "fully remote": "yes",
    "hybrid": "hybrid",
    "on-site": "no",
    "onsite": "no",
    "in office": "no",
}

# A custom field that holds the job's country ("Country", "Job Country"), not "Country Manager".
_COUNTRY_FIELD = re.compile(r"(?:(?:job|work|location|posting|hiring) )?country(?: ?(?:code|name|/ ?region))?", re.I)
# Work that isn't tied to an office, so the office's address doesn't say where the job is.
_NO_OFFICE = re.compile(
    rf"{place.REMOTE.pattern}|{place.AREA_WORDS.pattern}|"
    r"\b(?:anywhere|worldwide|global|virtual|distributed|flexible|field|home office)\b",
    re.I,
)
MAX_LOCATION = 500  # what a Listing's location holds


def check_slug(slug: str) -> str:
    """The slug if it is a plain Greenhouse board token; ValueError otherwise."""
    if not isinstance(slug, str) or not SLUG.fullmatch(slug) or slug.lower() in NOT_BOARDS:
        raise ValueError(f"not a Greenhouse board slug: {slug!r}"[:200])
    return slug


def _day(stamp) -> date | None:
    """The date part of a Greenhouse ISO timestamp, or None."""
    try:
        return date.fromisoformat(str(stamp)[:10])
    except ValueError:
        return None


def _meta_text(value) -> str:
    """A metadata value as short text (lists joined, money objects as 'amount unit')."""
    if isinstance(value, list):
        return ", ".join(_meta_text(v) for v in value if v not in (None, ""))
    if isinstance(value, dict):
        return " ".join(str(value.get(k)) for k in ("amount", "unit") if value.get(k))
    return "" if value is None else str(value).strip()


def _offices(j: dict) -> list[tuple[str, str, str]]:
    """(name, address, country) of each office on the posting that has an address, or that is named after a country
    ("US", "Canada Locations" on Stripe, which gives no addresses). The country is the address's last part when that
    is a country's name ("Novato, California, United States"), else ""."""
    out = []
    for o in j["offices"] if isinstance(j.get("offices"), list) else []:
        if not isinstance(o, dict):
            continue
        name, address = (" ".join(str(o.get(k) or "").split()) for k in ("name", "location"))
        last = (
            address.rsplit(",", 1)[-1].strip() if address else re.sub(r" (?:location|office)s?$", "", name, flags=re.I)
        )
        country = last if last.lower() in place.COUNTRIES else ""
        if address or country:
            out.append((name, address, country))
    return out


def _full(where: str, offices: list[tuple[str, str, str]]) -> str:
    """One place, completed from the office it names: the office's address for its bare city ("Cambridge") unless
    the name alone says as much, or the address after its name ("HQ (Austin, Texas, United States)")."""
    if "," in where or where.lower() in place.COUNTRIES or _NO_OFFICE.search(where):
        return where
    offices = [o for o in offices if o[1] and o[2]]
    city = {address for _, address, _ in offices if address.split(",")[0].lower() == where.lower()}
    named = {address for name, address, _ in offices if name.lower() == where.lower()}
    if len(city) == 1:
        full = city.pop()
        return where if place.places(where, "") == place.places(full, "") else full
    if len(named) == 1 and not city and not place.places(where, ""):
        return f"{where} ({named.pop()})"
    return where


def _location(j: dict) -> str:
    """Every place the posting's location names, "; " between them (or " | " as Anthropic writes, which reads the
    same)."""
    where = j.get("location")
    name = " ".join(str((where.get("name") if isinstance(where, dict) else "") or "").split())
    offices, names = _offices(j), [x for x in re.split(r"\s*[;•]\s*", name) if x]
    text = "; ".join(dict.fromkeys(_full(x, offices) for x in names))
    return text if len(text) <= MAX_LOCATION else "; ".join(dict.fromkeys(names))  # a long list keeps its short names


def _shown(where: str) -> str:
    """The places that fit in a Listing (whole places only)."""
    return where if len(where) <= MAX_LOCATION else where[:MAX_LOCATION].rpartition("; ")[0] or where[:MAX_LOCATION]


def _country(j: dict, where: str, remote: bool) -> str:
    """The country the posting's other fields state, for a location that names none; else "".

    A custom "Country" field comes first. Then the country of the job's offices, when they are all in one:
    on 10 real boards, 1,324 postings named a country and had such offices, and the two agreed on 99.4%. On
    the 111 remote ones it was 94%, so a remote job's office is not used. (Stripe's offices are only names: 96.5%
    of 518 agreed. They place 31 of its jobs, whose location is "N/A", "LOCATION" and the like.)

    A list too long to show in full gives every country it names, the US first: the cut may lose them."""
    if codes := [x for x in place.places(where, "") if len(x) == 2]:
        return ", ".join(sorted(codes, key=lambda c: c != "US")) if len(where) > MAX_LOCATION else ""
    for m in j.get("metadata") or []:
        if isinstance(m, dict) and _COUNTRY_FIELD.fullmatch(str(m.get("name") or "").strip()):
            stated = [x.strip() for x in _meta_text(m.get("value")).split(",")]
            if all(x.lower() in place.COUNTRIES or re.fullmatch(r"[A-Z]{2}", x) for x in stated):
                return ", ".join(stated)
    if remote or _NO_OFFICE.search(where) or place.REMOTE.search(str(j.get("title") or "")):
        return ""
    countries = {place.COUNTRIES.get(country.lower()): country for _, _, country in _offices(j)}
    return next(iter(countries.values())) if len(countries) == 1 else ""


def _hints(j: dict) -> dict[str, str]:
    """Facts from the posting's custom fields and department, under HINT_KEYS names."""
    hints: dict[str, str] = {}
    for m in j.get("metadata") or []:
        if not isinstance(m, dict):
            continue
        name, value = str(m.get("name") or "").lower(), _meta_text(m.get("value"))
        if not value:
            continue
        if "employment type" in name or "job type" in name or name in ("type", "commitment", "time type"):
            if kind := _TYPES.get(value.lower()):
                hints.setdefault("employment_type", kind)
        elif "remote" in name or "workplace" in name or "location type" in name:
            if where := _REMOTE.get(value.lower()):
                hints.setdefault("remote", where)
        elif "salary" in name or "pay range" in name or "compensation" in name:
            hints.setdefault("salary", value[:200])
    departments = [d.get("name") for d in j.get("departments") or [] if isinstance(d, dict) and d.get("name")]
    if departments:
        hints["category"] = str(departments[0])
    return hints


def _listing(j: dict, slug: str) -> Listing | None:
    """One posting as a Listing, or None when it has no title, id or http(s) link."""
    if not isinstance(j, dict) or j.get("id") is None or not str(j.get("title") or "").strip():
        return None
    url = str(j.get("absolute_url") or "")
    if not url.lower().startswith(("http://", "https://")):
        return None
    text, hidden = html_to_text(str(j.get("content") or ""))  # unescapes Greenhouse's escaped HTML
    jid = str(j["id"])
    where, hints = _location(j), _hints(j)
    hints["country"] = _country(j, where, hints.get("remote") == "yes")
    try:
        return Listing(
            company=str(j.get("company_name") or slug),
            title=str(j["title"]),
            url=url,
            location=_shown(where),
            posted_at=_day(j.get("first_published")) or _day(j.get("updated_at")),
            description=mark_hidden(text, hidden)[:MAX_DESC],
            ats="greenhouse",
            ats_job_id=jid,
            source_ref=jid,
            hints=hints,
        )
    except ValueError:
        return None


def fetch(slug: str, opts: FeedOptions | None = None) -> list[Listing]:
    """Every open posting on a Greenhouse board (US or EU hosted), with descriptions, dates and facts."""
    opts = opts or FeedOptions()
    data = get_json(API + quote(check_slug(slug), safe="") + "/jobs", {"content": "true"})
    rows = (data.get("jobs") or []) if isinstance(data, dict) else []
    out: list[Listing] = []
    for j in rows:
        x = _listing(j, slug)
        if x is None or (opts.since and x.posted_at and x.posted_at < opts.since):
            continue
        out.append(x)
        if len(out) >= opts.max_results:
            break
    return out


def board_of(url: str) -> str | None:
    """The Greenhouse board slug in a US or EU Greenhouse link (board, posting or embed), else None."""
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").lower()
    except (ValueError, AttributeError):
        return None
    if parts.scheme.lower() not in ("http", "https") or host not in HOSTS:
        return None
    path = [p for p in parts.path.split("/") if p]
    if not path:
        return None
    if path[0].lower() == "embed":
        slug = parse_qs(parts.query).get("for", [""])[0] if len(path) > 1 and path[1] in EMBEDS else ""
    elif len(path) == 1 or (len(path) >= 2 and path[1] == "jobs"):
        slug = path[0]  # /{slug}, /{slug}/jobs, /{slug}/jobs/{id}
    else:
        return None
    try:
        return check_slug(slug)
    except ValueError:
        return None


BOARD = register_board(
    BoardFeed(
        ats="greenhouse",
        fetch=fetch,
        board_of=board_of,
        example="figma",
        public_use="allowed",
        terms="Public use: allowed, an employer's own board on its ATS: show facts and link to the employer's "
        "posting. Public Greenhouse Job Board API (no key), documented for building careers sites; one request "
        "per board.",
        hosts=("boards-api.greenhouse.io",),
    )
)
