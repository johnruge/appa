"""The describe queue: fetch posting text for open jobs whose source didn't include it, with the feed's own
describe(). Bounded per pass; public jobs first, then jobs whose title says new grad or entry (the title alone
is often wrong about those), then jobs with no clear level, new ones before old. Each pass takes a few jobs
from many hosts, and each request is paced per host (limits.py). A job whose text keeps failing is retried
with growing waits and then left alone; a host that asks us to slow down is waited for, which isn't the
job's failure. When text arrives the job is re-tagged.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

import httpx
from psycopg_pool import ConnectionPool

from appa import feeds
from appa.feeds import Listing
from appa.poller import limits, tagging
from appa.poller.config import Settings

log = logging.getLogger(__name__)


def _describer(kind: str, name: str) -> Callable[[Listing], str] | None:
    """The describe() of the feed behind a source, if it has one."""
    feed = (feeds.boards_registry() if kind == "board" else feeds.lists_registry()).get(name)
    return getattr(feed, "describe", None)


LEASE = timedelta(minutes=30)  # a picked job isn't picked by another poller process for this long


# How much a job needs its text, most first: titles that claim a beginner's job, then no clear level.
_NEED = (
    "CASE WHEN level IN ('new_grad', 'entry') THEN 0 WHEN level IN ('unconfirmed', 'intern', 'mixed') THEN 1 ELSE 2 END"
)
_DUE = f"""
    WITH waiting AS (
      SELECT id, public, first_seen_at, {_NEED} AS need, {limits.pace_key_sql("url")} AS host
      FROM jobs
      WHERE NOT has_text AND closed_at IS NULL AND describe_tries < %(tries)s
        AND (describe_after IS NULL OR describe_after <= %(now)s)),
    ranked AS (
      SELECT w.*, row_number() OVER (PARTITION BY host ORDER BY public DESC, need, first_seen_at DESC, id) AS turn
      FROM waiting w
      WHERE NOT EXISTS (SELECT 1 FROM fetch_limits f WHERE f.host = w.host AND f.paused_until > now())),
    picked AS (
      SELECT j.id, r.need, r.turn FROM jobs j JOIN ranked r ON r.id = j.id
      WHERE r.turn <= %(per_host)s
        AND NOT j.has_text AND (j.describe_after IS NULL OR j.describe_after <= %(now)s)
        AND EXISTS (SELECT 1 FROM job_sightings js WHERE js.job_id = j.id)
      ORDER BY j.public DESC, r.need, r.turn, j.first_seen_at DESC
      LIMIT %(n)s FOR UPDATE OF j SKIP LOCKED),
    leased AS (
      UPDATE jobs j SET describe_after = %(lease)s FROM picked p WHERE j.id = p.id
      RETURNING j.id, j.company, j.title, j.url, j.location, j.ats, j.ats_job_id, j.describe_tries,
                j.public, j.first_seen_at, p.need, p.turn)
    SELECT l.id, l.company, l.title, l.url, l.location, l.ats, l.ats_job_id, l.describe_tries,
           (SELECT array_agg(s.kind || ':' || s.name ORDER BY (s.kind = 'board') DESC)
            FROM job_sightings js JOIN sources s ON s.id = js.source_id WHERE js.job_id = l.id) AS feeds
    FROM leased l
    ORDER BY l.public DESC, l.need, l.turn, l.first_seen_at DESC
"""


def due(pool: ConnectionPool, settings: Settings, now: datetime) -> list[dict]:
    """Claim open jobs with no text yet that are due a try, a few per host and none from a paused host, with
    every source that saw them. Claiming pushes describe_after forward, so two poller processes never fetch
    the same text."""
    params = {
        "tries": settings.describe_tries, "now": now, "n": settings.describe_batch,
        "per_host": settings.describe_per_host, "lease": now + LEASE,
    }  # fmt: skip
    with pool.connection() as conn:
        return conn.execute(_DUE, params).fetchall()


def _told_to_wait(e: Exception) -> bool:
    """Whether a fetch failed only because the host wants fewer requests (429, or its pause isn't over)."""
    return isinstance(e, limits.HostPaused) or (isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 429)


def describe_one(pool: ConnectionPool, job: dict, settings: Settings, now: datetime) -> bool:
    """Fetch one job's text with the first feed that can describe it and save it; returns True on success."""
    try:
        listing = Listing(
            company=job["company"], title=job["title"], url=job["url"], location=job["location"], ats=job["ats"],
            ats_job_id=job["ats_job_id"],
        )  # fmt: skip
        describers = [d for d in (_describer(*f.split(":", 1)) for f in job["feeds"]) if d]
    except ValueError:  # a stored row a Listing won't accept: nothing can describe it
        describers = []
    text, ok, wait = "", False, False
    for describe in describers[:2]:
        try:
            text = tagging.visible_text(describe(listing))
        except Exception as e:  # feeds raise httpx and parse errors; any of them means "not this time"
            log.info("describe failed for job %s: %s", job["id"], type(e).__name__)
            wait = wait or _told_to_wait(e)
            continue
        if text:
            ok = True
            break
    with pool.connection() as conn:
        if ok:
            tagging.save_text(conn, job["id"], text, now)
            tagging.tag_safely(conn, job["id"])
        elif wait:  # try again after the host's pause, without using up one of the job's tries
            conn.execute("UPDATE jobs SET describe_after = %s WHERE id = %s", (now + settings.min_pause, job["id"]))
        else:
            tries = job["describe_tries"] + 1 if describers else settings.describe_tries  # nothing can describe it
            conn.execute(
                "UPDATE jobs SET describe_tries = %s, describe_after = %s WHERE id = %s",
                (tries, now + timedelta(hours=2**tries), job["id"]),
            )
    return ok
