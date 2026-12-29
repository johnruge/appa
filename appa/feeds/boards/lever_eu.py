"""EU-region Lever job boards, through Lever's public postings API on its EU host (no key).

Lever hosts EU customers separately: their boards live at jobs.eu.lever.co/{slug} and the US API
(api.lever.co) returns [] for them. GET https://api.eu.lever.co/v0/postings/{slug}?mode=json returns
the same schema as the US API: id, text, categories (location, team, department, commitment),
hostedUrl, applyUrl, createdAt (ms), workplaceType, country, salaryRange and the description as HTML
and plain text. It pages with skip/limit. Lever documents this API for public job listings
(github.com/lever/postings-api); robots.txt allows all with Crawl-delay: 1, so pages are 1s apart.
"""

from __future__ import annotations

import time  # noqa: F401  (tests patch time.sleep through this module)
from urllib.parse import urlparse

from appa.feeds import BoardFeed, FeedOptions, Listing, register_board
from appa.feeds.boards import lever
from appa.feeds.boards.lever import check_slug as _check

API = "https://api.eu.lever.co/v0/postings/"
EU = lever.Site("api.eu.lever.co", "jobs.eu.lever.co", "lever_eu")
_NOT_BOARDS = {"robots.txt", "favicon.ico", "sitemap.xml"}


def fetch(slug: str, opts: FeedOptions | None = None) -> list[Listing]:
    """Every open posting on this company's EU Lever board, with descriptions, paged 100 at a time."""
    return lever.read(slug, opts, EU)


def board_of(url: str) -> str | None:
    """The board slug of a jobs.eu.lever.co/{slug} (or api.eu.lever.co/v0/postings/{slug}) link, or None."""
    try:
        p = urlparse(url.strip())
        host = (p.hostname or "").lower().rstrip(".")
    except (AttributeError, ValueError):
        return None
    parts = [x for x in p.path.split("/") if x]
    if host == "jobs.eu.lever.co" and parts:
        slug = parts[0]
    elif host == "api.eu.lever.co" and len(parts) >= 3 and parts[:2] == ["v0", "postings"]:
        slug = parts[2]
    else:
        return None
    if slug.lower() in _NOT_BOARDS:
        return None
    try:
        return _check(slug)
    except ValueError:
        return None


BOARD = register_board(
    BoardFeed(
        ats="lever_eu",
        fetch=fetch,
        board_of=board_of,
        example="quantinuum",
        public_use="allowed",
        terms="Public use: allowed, "
        "an employer's own board on its ATS: show facts and link to the employer's posting. "
        "Lever's public postings API (no key) on its EU host; robots.txt asks Crawl-delay: 1, so pages are 1s "
        "apart.",
        hosts=("api.eu.lever.co",),
    )
)
