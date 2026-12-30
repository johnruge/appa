"""Lever job boards (jobs.lever.co/{slug}), through Lever's public postings API (no key).

GET https://api.lever.co/v0/postings/{slug}?mode=json returns every open posting with id, text,
categories (location, team, department, commitment, allLocations), hostedUrl, createdAt (epoch ms),
workplaceType, country, salaryRange and the description as HTML and plain text; it pages with
skip/limit. Lever documents it for building job sites (github.com/lever/postings-api). EU customers
live on a separate host with the same schema (appa/feeds/boards/lever_eu.py reuses this module).

What a Listing gets: posted_at from createdAt; hints employment_type (from commitment), remote (from
workplaceType), country, salary (salaryRange) and category (department or team). `country` is the main
place's only, so the countries the other places name are added to it. The API can't filter by country.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime
from urllib.parse import quote, urlparse

from appa.core.ats_urls import parse_url
from appa.feeds import BoardFeed, FeedOptions, Listing, register_board
from appa.sources.http import get_json
from appa.sources.text import html_to_text, mark_hidden
from appa.tags import place

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Site:
    """One Lever region: the API host, the host postings link to, and the adapter name."""

    api_host: str
    jobs_host: str
    ats: str


US = Site("api.lever.co", "jobs.lever.co", "lever")

_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_TYPES = {
    "full-time": "full_time",
    "full time": "full_time",
    "part-time": "part_time",
    "part time": "part_time",
    "internship": "internship",
    "intern": "internship",
    "contract": "contract",
    "contractor": "contract",
    "temporary": "temporary",
    "fixed term": "contract",
    "fixed-term": "contract",
}
_REMOTE = {"remote": "yes", "hybrid": "hybrid", "onsite": "no", "on-site": "no"}
PAGE = 100
MAX_PAGES = 50
DELAY = 1.0
MAX_DESC = 100_000


def check_slug(slug: str) -> str:
    """The slug, if it is a safe Lever board name; else ValueError."""
    if not isinstance(slug, str) or not _SLUG.fullmatch(slug) or ".." in slug:
        raise ValueError(f"bad Lever slug: {slug!r}")
    return slug


def _day(ms) -> date | None:
    """Lever's createdAt (epoch milliseconds) -> date, or None."""
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=UTC).date()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _salary(s) -> str:
    """'148000-185000 USD per-year-salary' from salaryRange, or ''."""
    if not isinstance(s, dict) or not (s.get("min") or s.get("max")):
        return ""
    rng = "-".join(str(s[k]) for k in ("min", "max") if s.get(k))
    return " ".join(str(x) for x in (rng, s.get("currency"), s.get("interval")) if x)


def _places(j: dict) -> list[str]:
    """Every place the posting lists, its main one first."""
    cat = j.get("categories") if isinstance(j.get("categories"), dict) else {}
    every = cat.get("allLocations") if isinstance(cat.get("allLocations"), list) else []
    return list(dict.fromkeys(" ".join(str(x).split()) for x in (cat.get("location"), *every) if x))


def _country(j: dict) -> str:
    """Every country the posting is in. Lever's `country` covers the main place alone ("GB" for "London;
    New York, NY"), so the countries the other places name are added."""
    if not j.get("country"):
        return ""
    others = [place.country_region(x, "")[0] for x in _places(j)[1:]]
    return ", ".join(dict.fromkeys(c for c in (str(j["country"]), *others) if c))


def _hints(j: dict) -> dict[str, str]:
    """The facts the posting states, under HINT_KEYS names."""
    cat = j.get("categories") if isinstance(j.get("categories"), dict) else {}
    commitment = str(cat.get("commitment") or "")
    return {
        "employment_type": _TYPES.get(commitment.lower().strip(), ""),
        "level": "intern" if "intern" in commitment.lower() else "",
        "remote": _REMOTE.get(str(j.get("workplaceType") or "").lower(), ""),
        "country": _country(j),
        "salary": _salary(j.get("salaryRange")),
        "category": str(cat.get("department") or cat.get("team") or ""),
    }


def _description(j: dict) -> str:
    """Description, lists, salary note and closing text as plain text, hidden text flagged (as in
    appa/sources/ats.py)."""
    parts = [str(j.get("descriptionPlain") or "")]
    for lst in j.get("lists") or []:
        if isinstance(lst, dict):
            parts.append(f"{lst.get('text') or ''}\n{html_to_text(str(lst.get('content') or ''))[0]}")
    parts += [str(j.get(k) or "") for k in ("salaryDescriptionPlain", "additionalPlain")]
    hidden: list[str] = []
    for k in ("description", "additional", "salaryDescription"):
        hidden += html_to_text(str(j.get(k) or ""))[1]
    for lst in j.get("lists") or []:
        if isinstance(lst, dict):
            hidden += html_to_text(str(lst.get("content") or ""))[1]
    return mark_hidden("\n\n".join(p for p in parts if p.strip()), hidden)[:MAX_DESC]


def _location(j: dict) -> str:
    """All of the posting's places, joined. A main place in the US that doesn't say so ("Remote") gets it, unless it
    names an area ("Remote - EMEA")."""
    places = _places(j)
    in_us = str(j.get("country") or "").upper() == "US"
    if places and in_us and not place.AREA_WORDS.search(places[0]) and not place.places(places[0], ""):
        places[0] += ", United States"
    return "; ".join(places)


def _listing(j: dict, slug: str, site: Site) -> Listing:
    """One posting as a Listing (ValueError when a required field is missing or bad)."""
    if not isinstance(j, dict) or not j.get("id"):
        raise ValueError("not a posting")
    url = str(j.get("hostedUrl") or "")
    if (urlparse(url).hostname or "").lower() != site.jobs_host:
        raise ValueError(f"unexpected posting link {url[:100]!r}")
    jid = str(j["id"])
    return Listing(
        company=slug,
        title=str(j.get("text") or ""),
        url=url,
        location=_location(j)[:500],
        posted_at=_day(j.get("createdAt")),
        description=_description(j),
        ats=site.ats,
        ats_job_id=jid,
        source_ref=jid,
        hints=_hints(j),
    )


def read(slug: str, opts: FeedOptions | None, site: Site) -> list[Listing]:
    """Every open posting on one Lever board of `site`, with descriptions, paged 100 at a time."""
    opts = opts or FeedOptions()
    url = f"https://{site.api_host}/v0/postings/" + quote(check_slug(slug), safe="")
    out, seen = [], set()
    for page in range(MAX_PAGES):
        if page:
            time.sleep(DELAY)
        rows = get_json(url, {"mode": "json", "skip": page * PAGE, "limit": PAGE})
        if not isinstance(rows, list) or not rows:
            break
        for j in rows:
            try:
                x = _listing(j, slug, site)
            except ValueError as e:
                log.debug("skipping lever posting on %s: %s", slug, e)
                continue
            if x.ats_job_id in seen or (opts.since and x.posted_at and x.posted_at < opts.since):
                continue
            seen.add(x.ats_job_id)
            out.append(x)
            if len(out) >= opts.max_results:
                return out
        if len(rows) < PAGE:
            break
    return out


def fetch(slug: str, opts: FeedOptions | None = None) -> list[Listing]:
    """Every open posting on this company's Lever board, with descriptions, dates and facts."""
    return read(slug, opts, US)


def board_of(url: str) -> str | None:
    """The Lever board slug in a link, if it is a (US) Lever link."""
    ref = parse_url(url)
    if not (ref and ref.ats == "lever" and ref.slug):
        return None
    try:
        return check_slug(ref.slug)
    except ValueError:
        return None


BOARD = register_board(
    BoardFeed(
        ats="lever",
        fetch=fetch,
        board_of=board_of,
        example="palantir",
        public_use="allowed",
        terms="Public use: allowed, an employer's own board on its ATS: show facts and link to the employer's "
        "posting. Lever's public postings API (no key), documented for building job sites; 100 postings a "
        "page, 1s apart.",
        hosts=("api.lever.co",),
    )
)
