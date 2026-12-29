"""The describe queue: fetch posting text for open jobs whose source didn't include it, with the feed's own
describe(). Bounded per round, public and new jobs first, each request paced per host (limits.py). A job
whose text keeps failing is retried with growing waits and then left alone. When text arrives the job is
re-tagged.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

from psycopg_pool import ConnectionPool

from appa import feeds
from appa.feeds import Listing
from appa.poller import tagging
from appa.poller.config import Settings

log = logging.getLogger(__name__)


def _describer(kind: str, name: str) -> Callable[[Listing], str] | None:
    """The describe() of the feed behind a source, if it has one."""
    feed = (feeds.boards_registry() if kind == "board" else feeds.lists_registry()).get(name)
    return getattr(feed, "describe", None)


LEASE = timedelta(minutes=30)  # a picked job isn't picked by another poller process for this long


def due(pool: ConnectionPool, settings: Settings, now: datetime) -> list[dict]:
    """Claim open jobs with no text yet that are due a try (public and new first), with every source that saw
    them. Claiming pushes describe_after forward, so two poller processes never fetch the same text."""
    with pool.connection() as conn:
        return conn.execute(
            """
            WITH picked AS (
              SELECT j.id FROM jobs j
              WHERE NOT j.has_text AND j.closed_at IS NULL AND j.describe_tries < %(tries)s
                AND (j.describe_after IS NULL OR j.describe_after <= %(now)s)
                AND EXISTS (SELECT 1 FROM job_sightings js WHERE js.job_id = j.id)
              ORDER BY j.public DESC, j.first_seen_at DESC
              LIMIT %(n)s FOR UPDATE SKIP LOCKED),
            leased AS (
              UPDATE jobs j SET describe_after = %(lease)s FROM picked WHERE j.id = picked.id
              RETURNING j.id, j.company, j.title, j.url, j.location, j.ats, j.ats_job_id, j.describe_tries,
                        j.public, j.first_seen_at)
            SELECT l.id, l.company, l.title, l.url, l.location, l.ats, l.ats_job_id, l.describe_tries,
                   (SELECT array_agg(s.kind || ':' || s.name ORDER BY (s.kind = 'board') DESC)
                    FROM job_sightings js JOIN sources s ON s.id = js.source_id WHERE js.job_id = l.id) AS feeds
            FROM leased l
            ORDER BY l.public DESC, l.first_seen_at DESC
            """,
            {"tries": settings.describe_tries, "now": now, "n": settings.describe_batch, "lease": now + LEASE},
        ).fetchall()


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
    text, ok = "", False
    for describe in describers[:2]:
        try:
            text = tagging.visible_text(describe(listing))
        except Exception as e:  # feeds raise httpx and parse errors; any of them means "not this time"
            log.info("describe failed for job %s: %s", job["id"], type(e).__name__)
            continue
        if text:
            ok = True
            break
    with pool.connection() as conn:
        if ok:
            tagging.save_text(conn, job["id"], text, now)
            tagging.tag_safely(conn, job["id"])
        else:
            tries = job["describe_tries"] + 1 if describers else settings.describe_tries  # nothing can describe it
            conn.execute(
                "UPDATE jobs SET describe_tries = %s, describe_after = %s WHERE id = %s",
                (tries, now + timedelta(hours=2**tries), job["id"]),
            )
    return ok
