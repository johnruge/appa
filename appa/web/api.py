"""The public API's routes (JSON, no login; all GET but the last). See docs/board-spec.md, "Interfaces".

    /api/jobs        a page of jobs: {jobs, next_cursor, reading, total_estimate}
    /api/jobs/{id}   one job with its main points, evidence, dates, sources and when it was last checked
    /api/facets      counts per level, family, sponsorship, workplace and job type
    /api/places      every U.S. state and city with live jobs, and its job count
    /api/stats       jobs live, new today, sources read in the last day, last read, and server counters
    /health          {"status": "ok"} when the database answers
    POST /api/match  the jobs that fit a résumé, best first, under /api/jobs' filters (appa/web/matching.py)

Every parameter is checked: an unknown, repeated or bad one is a 400 that says what to fix. Only
facts and short quotes are served; the posting's whole text (job_text) is never read by this role or sent.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import asdict
from datetime import date, datetime

import psycopg
from fastapi import FastAPI, Request
from psycopg import sql

from appa.search import BadQuery, Query, facets, find
from appa.search.engine import COLUMNS, TZ
from appa.store import db
from appa.web import matching, replies

log = logging.getLogger("appa.web")

FILTERS = (
    "q", "level", "window", "sponsorship", "citizenship", "clearance", "workplace", "region", "place",
    "job_type", "family", "salary_min", "deadline_within", "hide_reposts", "level_words",
)  # fmt: skip
PAGING = ("cursor", "page", "limit")
MAX_PARAMS = 30
MAX_VALUE = 500  # characters in one parameter (q itself is capped lower by the search)
MAX_SNIPPET = 400  # characters of an evidence quote
_NAME = re.compile(r"[a-z_]{1,32}")
_ID = re.compile(r"[1-9][0-9]{0,18}")
_MAX_ID = 2**63 - 1
STATS_TTL = 30  # seconds the job counts in /api/stats are reused


def _params(request: Request, allowed: tuple[str, ...]) -> dict[str, str]:
    """The query parameters as a dict; BadQuery if one is unknown, repeated or too long."""
    items = request.query_params.multi_items()
    if len(items) > MAX_PARAMS:
        raise BadQuery("too many parameters")
    out: dict[str, str] = {}
    for name, value in items:
        if name not in allowed:
            if not allowed:
                raise BadQuery("this address takes no parameters")
            shown = name if _NAME.fullmatch(name) else "a parameter"
            raise BadQuery(f"{shown} is not a parameter here; use: {', '.join(allowed)}")
        if name in out:
            raise BadQuery(f"{name} was given more than once; use a comma list instead")
        if len(value) > MAX_VALUE:
            raise BadQuery(f"{name} is too long")
        out[name] = value
    return out


def _flag(params: dict[str, str], name: str, default: bool) -> bool:
    """A yes/no parameter: true/false, 1/0, yes/no or on/off."""
    value = params.get(name, "").strip().lower()
    if not value:
        return default
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise BadQuery(f"{name} must be true or false")


def _query(params: dict[str, str]) -> Query:
    """The search Query for these parameters (Query checks every value)."""
    try:
        return _build(params)
    except BadQuery as exc:  # Query calls the level filter "levels"; the API calls it "level"
        message = str(exc)
        if message.startswith("levels "):
            raise BadQuery("level " + message.removeprefix("levels ")) from None
        raise


def _build(params: dict[str, str]) -> Query:
    """The Query, built straight from the parameters."""
    return Query(
        q=params.get("q", ""),
        levels=params.get("level"),
        window=params.get("window"),
        sponsorship=params.get("sponsorship"),
        citizenship=params.get("citizenship"),
        clearance=params.get("clearance"),
        workplace=params.get("workplace"),
        region=params.get("region"),
        place=params.get("place"),
        job_type=params.get("job_type"),
        family=params.get("family"),
        salary_min=params.get("salary_min"),
        deadline_within=params.get("deadline_within"),
        hide_reposts=_flag(params, "hide_reposts", False),
        use_level_words=_flag(params, "level_words", True),
        cursor=params.get("cursor"),
        page=params.get("page"),
        limit=params.get("limit"),
    )


def _plain(value):
    """A value ready for JSON: dates and times as ISO text."""
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def search(query: Query):
    """One page of public jobs (a search Page), newest dropped first."""
    with db.connect() as conn:
        return find(conn, query)


def jobs(request: Request):
    """One page of public jobs, newest dropped first."""
    return replies.cached(request, asdict(search(_query(_params(request, FILTERS + PAGING)))), 30)


def counts(request: Request):
    """Counts per level, family, sponsorship, workplace and job type under the same filters as /api/jobs."""
    query = _query(_params(request, FILTERS))
    with db.connect() as conn:
        out = facets(conn, query)
    return replies.cached(request, out, 30)


_JOB = "SELECT {cols}, has_text, last_seen_at, last_checked_at FROM jobs WHERE id = %s AND public"
_POINTS = "SELECT duties, asks, more FROM job_points WHERE job_id = %s"
_EVIDENCE = "SELECT tag, value, rule, snippet FROM job_evidence WHERE job_id = %s ORDER BY tag, rule"
# Only sources whose jobs we may show are named. The sighting's own URL is never sent: it may be a list's.
_SOURCES = """
    SELECT s.kind, s.name, s.company, s.public_use, js.first_seen_at, js.last_seen_at
    FROM job_sightings js JOIN sources s ON s.id = js.source_id
    WHERE js.job_id = %s AND s.public_use IN ('allowed', 'attribution')
    ORDER BY js.first_seen_at, s.name
"""


def _sources(conn, job_id: int) -> list[dict]:
    """Where the job was seen; empty (and logged) if this role may not read sightings yet."""
    try:
        with conn.transaction():
            rows = conn.execute(_SOURCES, (job_id,)).fetchall()
    except psycopg.errors.InsufficientPrivilege:
        log.warning("appa_web can't read job_sightings: run the migration that grants it")
        return []
    return [{k: _plain(v) for k, v in r.items()} for r in rows]


def job(request: Request, id: str):
    """One public job: its facts, each tag's evidence, both dates, its sources and when it was last checked."""
    _params(request, ())
    if not _ID.fullmatch(id) or int(id) > _MAX_ID:
        raise BadQuery("a job id is a whole number")
    out = read_job(int(id))
    if out is None:
        return replies.error(404, "not_found", "There is no such job.")
    return replies.cached(request, out, 60)


def read_job(ident: int) -> dict | None:
    """One public job as job() sends it, or None."""
    cols = sql.SQL(", ").join(sql.Identifier(c) for c in COLUMNS)
    with db.connect() as conn:
        row = conn.execute(sql.SQL(_JOB).format(cols=cols), (ident,)).fetchone()
        if row is None:
            return None
        evidence = conn.execute(_EVIDENCE, (ident,)).fetchall()
        points = conn.execute(_POINTS, (ident,)).fetchone()
        sources = _sources(conn, ident)
    out = {k: _plain(row[k]) for k in COLUMNS}
    out["reposted"] = row["repost_of"] is not None
    out["closed"] = row["closed_at"] is not None
    checked = max(t for t in (row["last_seen_at"], row["last_checked_at"]) if t is not None)
    out["last_checked_at"] = _plain(checked)
    out["posting_read"] = row["has_text"]  # false for a job that closed unread: its tags are from its title and labels
    out["duties"] = points["duties"] if points else []  # the posting's own words, cut short; see appa.tags.points
    out["asks"] = points["asks"] if points else []
    out["more_points"] = points["more"] if points else 0  # how many others the posting has
    out["evidence"] = [{**e, "snippet": (e["snippet"] or "")[:MAX_SNIPPET]} for e in evidence]
    out["sources"] = sources
    return out


# ---- places -----------------------------------------------------------------------------------------

PLACES_TTL = 300  # seconds the place list is reused
MAX_PLACE_LIST = 2_000
_PLACES = """
    SELECT p AS place, count(*) AS jobs FROM jobs CROSS JOIN LATERAL unnest(places) AS p
    WHERE public AND closed_at IS NULL AND p LIKE 'US-%%' GROUP BY p ORDER BY count(*) DESC, p LIMIT %s
"""


class _Places:
    """The places with live jobs and how many each has, from the database at most every PLACES_TTL seconds."""

    def __init__(self):
        """Nothing cached yet."""
        self._lock = threading.Lock()
        self._value: list[dict] | None = None
        self._until = 0.0

    def get(self) -> list[dict]:
        """[{place, jobs}], most jobs first."""
        with self._lock:
            if self._value is not None and time.monotonic() < self._until:
                return self._value
        with db.connect() as conn:
            rows = conn.execute(_PLACES, (MAX_PLACE_LIST,)).fetchall()
        value = [{"place": r["place"], "jobs": r["jobs"]} for r in rows]
        with self._lock:
            self._value, self._until = value, time.monotonic() + PLACES_TTL
        return value


place_list = _Places()


def places(request: Request):
    """Every U.S. state and city with live jobs and how many each has, for the place filter. A job in several
    places counts in each."""
    _params(request, ())
    return replies.cached(request, {"places": place_list.get()}, PLACES_TTL)


# ---- stats ------------------------------------------------------------------------------------------

_STATS = """
    SELECT
      (SELECT count(*) FROM jobs WHERE public AND closed_at IS NULL) AS jobs_live,
      (SELECT count(*) FROM jobs WHERE public AND closed_at IS NULL
         AND dropped_at >= (date_trunc('day', now() AT TIME ZONE %(tz)s) AT TIME ZONE %(tz)s)) AS new_today,
      (SELECT count(DISTINCT source_id) FROM poll_runs
         WHERE ok AND finished_at >= now() - interval '1 day') AS sources_read_last_day,
      (SELECT max(finished_at) FROM poll_runs WHERE ok) AS last_read_at
"""


class _JobStats:
    """The job counts for /api/stats, reused for STATS_TTL seconds so a busy page costs one query."""

    def __init__(self):
        """Nothing cached yet."""
        self._lock = threading.Lock()
        self._value: dict | None = None
        self._until = 0.0

    def get(self) -> dict:
        """The counts, from the database at most every STATS_TTL seconds."""
        with self._lock:
            if self._value is not None and time.monotonic() < self._until:
                return self._value
        with db.connect() as conn:
            row = conn.execute(_STATS, {"tz": TZ}).fetchone()
        value = {k: _plain(v) for k, v in row.items()}
        with self._lock:
            self._value, self._until = value, time.monotonic() + STATS_TTL
        return value


job_stats = _JobStats()


def stats(request: Request):
    """How big and fresh the board is, plus this server's request counters since it started."""
    _params(request, ())
    out = dict(job_stats.get())
    out["server"] = request.app.state.metrics.snapshot()
    return replies.cached(request, out, 15)


def health(request: Request):
    """{"status": "ok"} when the database answers; a 503 that says nothing more when it doesn't."""
    _params(request, ())
    try:
        with db.connect() as conn:
            conn.execute("SELECT 1").fetchone()
    except Exception as exc:  # any failure means unhealthy; the reason goes to the log only
        log.error("health check failed: %s", type(exc).__name__)
        return replies.error(503, "unavailable", "The site can't reach its database right now.")
    return replies.plain({"status": "ok"})


async def match(request: Request):
    """The jobs that fit the résumé in the body, best first, under the same filters as /api/jobs."""
    return await matching.answer(request, lambda: _query(_params(request, (*FILTERS, "page", "limit"))))


ROUTES = (
    ("/api/jobs", jobs),
    ("/api/jobs/{id}", job),
    ("/api/places", places),
    ("/api/facets", counts),
    ("/api/stats", stats),
    ("/health", health),
)


def add_routes(app: FastAPI) -> None:
    """Put every route above on the app (each must also be on the Door's public list)."""
    for path, handler in ROUTES:
        app.add_api_route(path, handler, methods=["GET"])
    app.add_api_route("/api/match", match, methods=["POST"])
