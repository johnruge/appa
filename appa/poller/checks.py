"""Direct checks: open jobs no complete source vouches for (seen only on lists, or not seen by any read in a
week) get their own link fetched about once a week. A 404 or 410 closes the job. Aggregator links are
never fetched. A job no source has listed and no check has confirmed for 45 days is closed as stale.
Known limit: many ATSs answer 200 for a closed posting (a "no longer available" page or a redirect to the
board), so a check only catches the ones that say 404/410.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from urllib.parse import urlparse

import httpx
from psycopg_pool import ConnectionPool

from appa.poller import limits, publish
from appa.poller.config import Settings
from appa.sources import http

log = logging.getLogger(__name__)

GONE = (404, 410)
STALE_AFTER = timedelta(days=45)


def due(pool: ConnectionPool, settings: Settings, now: datetime) -> list[dict]:
    """Claim open jobs due a direct check of their own link, oldest check first. Claiming sets last_checked_at,
    so two poller processes never check the same link (a check that never finishes is retried next week)."""
    with pool.connection() as conn:
        return conn.execute(
            f"""
            WITH picked AS (
              SELECT j.id FROM jobs j
              WHERE j.closed_at IS NULL AND coalesce(j.last_checked_at, j.first_seen_at) <= %(due)s
                AND (j.last_seen_at <= %(due)s OR NOT EXISTS (
                  SELECT 1 FROM job_sightings js JOIN sources s ON s.id = js.source_id
                  WHERE js.job_id = j.id AND s.complete))
                AND NOT {limits.closed_sql(limits.pace_key_sql("j.url"), limits.site_sql("j.url"))}
              ORDER BY coalesce(j.last_checked_at, j.first_seen_at)
              LIMIT %(limit)s FOR UPDATE SKIP LOCKED)
            UPDATE jobs j SET last_checked_at = %(now)s FROM picked WHERE j.id = picked.id
            RETURNING j.id, j.url
            """,
            {"due": now - settings.check_every, "limit": settings.check_batch, "now": now},
        ).fetchall()


def status(url: str) -> int | None:
    """The HTTP status of fetching the link (after redirects); None when there was no answer. Raises HostPaused when
    the link's own host is left alone just now, so that it wasn't asked."""
    limits.start_read(single=True)
    try:
        http.get_text(url)
        return 200
    except httpx.HTTPStatusError as e:
        return e.response.status_code
    except limits.HostPaused as e:
        host = urlparse(url).hostname or ""
        if e.host in (host, limits.pace_key(host)):
            raise
        return None  # it was asked, and showed a browser check or sent us on to a host that is paused
    except Exception as e:  # blocked, timed out, unreachable: unknown, not gone
        log.info("check of job link failed: %s", type(e).__name__)
        return None


def check_one(pool: ConnectionPool, job: dict, now: datetime) -> str:
    """Check one job's link; returns 'closed', 'open' or 'unknown', or 'later' when its host is left alone just now."""
    try:
        code = None if publish.is_aggregator(job["url"]) else status(job["url"])
    except limits.HostPaused:
        with pool.connection() as conn:
            conn.execute(  # not checked: due again as soon as its host is open (due() waits for that)
                "UPDATE jobs SET last_checked_at = NULL WHERE id = %s", (job["id"],)
            )
        return "later"
    result = "closed" if code in GONE else "open" if code and code < 400 else "unknown"
    with pool.connection() as conn:
        if result == "closed":
            conn.execute(
                "UPDATE jobs SET closed_at = %s, last_checked_at = %s, updated_at = %s "
                "WHERE id = %s AND closed_at IS NULL",
                (now, now, now, job["id"]),
            )
        elif result == "open":  # the employer still shows it: as good as a source listing it
            conn.execute("UPDATE jobs SET last_checked_at = %s, last_seen_at = %s WHERE id = %s", (now, now, job["id"]))
        else:  # try again next week; 45 days without a sighting closes it (close_stale)
            conn.execute("UPDATE jobs SET last_checked_at = %s WHERE id = %s", (now, job["id"]))
    return result


def close_stale(pool: ConnectionPool, now: datetime) -> int:
    """Close open jobs that no source has listed and no check has confirmed for 45 days; returns how many.
    (A check that finds the page bumps last_seen_at, so last_seen_at covers both.)"""
    with pool.connection() as conn:
        rows = conn.execute(
            """
            UPDATE jobs SET closed_at = %(now)s, updated_at = %(now)s
            WHERE closed_at IS NULL AND last_seen_at <= %(cut)s
            RETURNING id
            """,
            {"now": now, "cut": now - STALE_AFTER},
        ).fetchall()
    return len(rows)
