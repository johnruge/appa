"""Which jobs may be shown: only those a source we may show has seen, with a link to the employer's own page.

A link counts as the employer's own page when it is on an ATS or careers host:
- it matches an ATS link pattern (appa/core/ats_urls.py) or a registered board's board_of(), or
- its host is under one of the hosts a registered board calls (BoardFeed.hosts, e.g. myworkdayjobs.com), or
- it came from reading a company's own board (a board source on an employer ATS).
Aggregators (LinkedIn, Indeed, Jobright, Simplify...) never count, whatever else matches, and neither do
Workday sites meant for employees (internal, private, employee, conversion, recall in the site name).
"""

from __future__ import annotations

import re
from functools import lru_cache
from urllib.parse import urlparse

from appa import feeds
from appa.core.ats_urls import parse_url

SHOWABLE = ("allowed", "attribution")

# Hosts whose links are never the employer's page: job sites that relist other companies' postings.
AGGREGATORS = (
    "linkedin.com", "indeed.com", "jobright.ai", "simplify.jobs", "glassdoor.com", "ziprecruiter.com",
    "wellfound.com", "angel.co", "builtin.com", "handshake.com", "joinhandshake.com", "otta.com",
    "welcometothejungle.com", "hiring.cafe", "levels.fyi", "ycombinator.com", "workatastartup.com",
    "monster.com", "careerbuilder.com", "dice.com", "simplyhired.com", "talent.com", "jooble.org",
    "adzuna.com", "themuse.com", "himalayas.app", "remotive.com", "weworkremotely.com", "remoteok.com",
    "remoteok.io", "jobicy.com", "workingnomads.com", "arbeitnow.com", "findwork.dev", "github.com",
    "githubusercontent.com", "news.ycombinator.com", "jobspresso.co", "authenticjobs.com",
    "cryptojobslist.com", "larajobs.com", "nodesk.co", "python.org", "remotefirstjobs.com", "vuejobs.com",
    "theirstack.com", "jobdataapi.com", "rapidapi.com", "zapply.jobs", "hirly.ai", "lnkd.in", "bit.ly",
)  # fmt: skip

# Registered "boards" that are really job sites listing many companies: their links aren't employers'.
AGGREGATOR_FEEDS = ("jsearch_rapidapi",)

_INTERNAL = re.compile(r"internal|private|employee|conversion|recall", re.I)
_WORKDAY_HOSTS = ("myworkdayjobs.com", "myworkdaysite.com", "myworkday.com")
_LOCALE = re.compile(r"^[a-z]{2}-[a-z]{2}$", re.I)


def _host(url: str) -> str:
    """The link's lowercased host without a trailing dot."""
    return (urlparse(url).hostname or "").lower().rstrip(".")


def _under(host: str, domain: str) -> bool:
    """Whether host is domain or a subdomain of it."""
    return host == domain or host.endswith("." + domain)


def is_aggregator(url: str) -> bool:
    """Whether the link is on a job site that relists other companies' postings."""
    host = _host(url)
    return any(_under(host, d) for d in AGGREGATORS)


def employer_ats(ats: str) -> bool:
    """Whether a registered board feed reads employers' own ATS boards (not a job site or RSS aggregator)."""
    return ats not in AGGREGATOR_FEEDS and not ats.endswith("_rss")


@lru_cache(maxsize=1)
def ats_domains() -> tuple[str, ...]:
    """The domains employer ATS boards live on, from every registered board's hosts (api. and www. dropped)."""
    out = set()
    for ats, board in feeds.boards_registry().items():
        if not employer_ats(ats):
            continue
        for h in board.hosts:
            h = h.lower().strip(".")
            for prefix in ("api.", "www.", "boards-api.", "jobs.", "apply.", "app.", "careers."):
                h = h.removeprefix(prefix)
            if "." in h:
                out.add(h)
    return tuple(sorted(out))


def internal_workday(url: str) -> bool:
    """Whether the link is a Workday site meant for a company's own employees."""
    host = _host(url)
    if not any(_under(host, d) for d in _WORKDAY_HOSTS):
        return False
    parts = [p for p in urlparse(url).path.split("/") if p]
    if parts and _LOCALE.match(parts[0]):
        parts = parts[1:]
    if host.endswith("myworkdaysite.com") and len(parts) >= 3 and parts[0] == "recruiting":
        parts = parts[2:]  # myworkdaysite.com/recruiting/<tenant>/<site>/...
    site = parts[0] if parts else ""
    return bool(_INTERNAL.search(site) or _INTERNAL.search(host.split(".")[0]))


def employer_link(url: str, from_board: str | None = None) -> bool:
    """Whether the link is the employer's own posting page. `from_board` is the ATS of the board read that
    produced it, if any."""
    if not url.lower().startswith(("http://", "https://")) or is_aggregator(url) or internal_workday(url):
        return False
    if from_board and employer_ats(from_board):
        return True
    if parse_url(url):
        return True
    found = feeds.board_of(url)
    if found and employer_ats(found[0]):
        return True
    host = _host(url)
    return any(_under(host, d) for d in ats_domains())


def showable(public_uses_with_links: list[tuple[str, str, str | None]]) -> bool:
    """Whether a job may be shown, from its sightings as (source public_use, link, board ATS or None)."""
    return any(use in SHOWABLE and employer_link(url, ats) for use, url, ats in public_uses_with_links)
