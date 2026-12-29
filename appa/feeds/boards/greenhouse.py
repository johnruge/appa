"""Greenhouse job boards, US and EU hosted (job-boards[.eu].greenhouse.io/{slug}), through the public Job
Board API: GET https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true (no key; one response
holds the whole board, EU boards included).

What a Listing gets from that one response:
- posted_at from `first_published` (when the job first went live), not `updated_at` (any later edit);
- the description from `content` (HTML, entity-escaped), with hidden text flagged;
- hints from `metadata`, the board's custom fields, when they name an employment type, workplace or pay
  range, and the first department as the category.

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
    try:
        return Listing(
            company=str(j.get("company_name") or slug),
            title=str(j["title"]),
            url=url,
            location=str((j.get("location") or {}).get("name") or "")[:500],
            posted_at=_day(j.get("first_published")) or _day(j.get("updated_at")),
            description=mark_hidden(text, hidden)[:MAX_DESC],
            ats="greenhouse",
            ats_job_id=jid,
            source_ref=jid,
            hints=_hints(j),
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
