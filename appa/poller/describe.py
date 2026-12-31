"""The describe queue: fetch posting text for open jobs whose source didn't include it, with the feed's own detail()
or describe(), and ask the page of jobs whose country isn't clear (appa/poller/scoping.py). No job is shown
before that, so the ones that only wait for it (jobs.waiting) come first, and the ones that may not be shown
anyway last. Within each, jobs whose title says new grad or entry (the title alone is often wrong about those) go
before jobs with no clear level, and new ones before old. Bounded per pass: each takes a few jobs from many
hosts, and each request is paced per host (limits.py). A job whose text keeps failing is retried with growing
waits, and then once a week, after all the others, for as long as it is hidden for that; a host that asks us to
slow down is waited for, which isn't the job's failure. When text arrives the job is re-tagged, and shown if it
may be.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta

import httpx
from psycopg import Connection
from psycopg_pool import ConnectionPool

from appa import feeds
from appa.feeds import Detail, Listing
from appa.poller import limits, save, scoping, tagging
from appa.poller.config import Settings

log = logging.getLogger(__name__)


def _describer(kind: str, name: str) -> Callable[[Listing], Detail | str] | None:
    """The detail() of the feed behind a source (its page's text and facts), else its describe() (text only)."""
    feed = (feeds.boards_registry() if kind == "board" else feeds.lists_registry()).get(name)
    return getattr(feed, "detail", None) or getattr(feed, "describe", None)


LEASE = timedelta(minutes=30)  # a picked job isn't picked by another poller process for this long


# How much a job needs its text, most first: titles that claim a beginner's job, then no clear level.
_NEED = (
    "CASE WHEN level IN ('new_grad', 'entry') THEN 0 WHEN level IN ('unconfirmed', 'intern', 'mixed') THEN 1 ELSE 2 END"
)
_DUE = f"""
    WITH unread AS (
      SELECT id, waiting AND describe_tries < %(tries)s AS waiting, first_seen_at, {_NEED} AS need,
             {limits.pace_key_sql("url")} AS host, {limits.site_sql("url")} AS site
      FROM jobs
      WHERE (NOT has_text OR country_check <> 'ok') AND closed_at IS NULL AND (describe_tries < %(tries)s OR waiting)
        AND (describe_after IS NULL OR describe_after <= %(now)s)),
    refused AS (
      SELECT js.job_id FROM sources s JOIN job_sightings js ON js.source_id = s.id WHERE s.last_error = 'challenge'),
    ranked AS (
      SELECT u.*, row_number() OVER (PARTITION BY host
               ORDER BY id IN (SELECT job_id FROM refused), waiting DESC, need, first_seen_at DESC, id) AS turn
      FROM unread u WHERE NOT {limits.closed_sql("u.host", "u.site")}),
    picked AS (
      SELECT j.id, r.need, r.turn, r.waiting FROM jobs j JOIN ranked r ON r.id = j.id
      WHERE r.turn <= %(per_host)s
        AND (NOT j.has_text OR j.country_check <> 'ok') AND (j.describe_after IS NULL OR j.describe_after <= %(now)s)
        AND EXISTS (SELECT 1 FROM job_sightings js WHERE js.job_id = j.id)
      ORDER BY r.waiting DESC, r.need, r.turn, j.first_seen_at DESC
      LIMIT %(n)s FOR UPDATE OF j SKIP LOCKED),
    leased AS (
      UPDATE jobs j SET describe_after = %(lease)s FROM picked p WHERE j.id = p.id
      RETURNING j.id, j.company, j.title, j.url, j.location, j.ats, j.ats_job_id, j.describe_tries,
                p.waiting, j.first_seen_at, p.need, p.turn)
    SELECT l.id, l.company, l.title, l.url, l.location, l.ats, l.ats_job_id, l.describe_tries,
           (SELECT array_agg(s.kind || ':' || s.name ORDER BY (s.kind = 'board') DESC)
            FROM job_sightings js JOIN sources s ON s.id = js.source_id WHERE js.job_id = l.id) AS feeds,
           (SELECT js.hints FROM job_sightings js JOIN sources s ON s.id = js.source_id
            WHERE js.job_id = l.id AND s.kind = 'board' ORDER BY js.last_seen_at DESC LIMIT 1) AS hints
    FROM leased l
    ORDER BY l.waiting DESC, l.need, l.turn, l.first_seen_at DESC
"""


def due(pool: ConnectionPool, settings: Settings, now: datetime) -> list[dict]:
    """Claim open jobs with no text yet, or no clear country, that are due a try: a few per host and none from one
    that is closed to us, with every source that saw them. The jobs of a board that showed a browser check come after
    the host's others. Claiming pushes describe_after forward, so two poller processes never fetch the same text."""
    params = {
        "tries": settings.describe_tries, "now": now, "n": settings.describe_batch,
        "per_host": settings.describe_per_host, "lease": now + LEASE,
    }  # fmt: skip
    with pool.connection() as conn:
        return conn.execute(_DUE, params).fetchall()


def _told_to_wait(e: Exception) -> bool:
    """Whether a fetch failed only because of the host: a 429, a browser check, or its pause isn't over."""
    return isinstance(e, limits.HostPaused) or (isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 429)


def describe_one(pool: ConnectionPool, job: dict, settings: Settings, now: datetime) -> bool:
    """Fetch one job's text, and what its page says of its place, with the first feed that can, and save them; a
    job that turns out not to be one appa keeps is dropped. Returns True on success."""
    try:
        listing = Listing(
            company=job["company"], title=job["title"], url=job["url"], location=job["location"], ats=job["ats"],
            ats_job_id=job["ats_job_id"], hints=job["hints"] or {},
        )  # fmt: skip
        describers = [d for d in (_describer(*f.split(":", 1)) for f in job["feeds"]) if d]
    except ValueError:  # a stored row a Listing won't accept: nothing can describe it
        describers = []
    text, page, ok, wait = "", None, False, timedelta(0)
    for describe in describers[:2]:
        limits.start_read(single=True)
        try:
            got = describe(listing)
            page = got if isinstance(got, Detail) else None
            text = tagging.visible_text(page.text if page else got)
        except Exception as e:  # feeds raise httpx and parse errors; any of them means "not this time"
            log.info("describe failed for job %s: %s", job["id"], type(e).__name__)
            if _told_to_wait(e):  # a page that shows a browser check lets the others go first
                left = timedelta(seconds=getattr(e, "left", 0))
                wait = max(wait, left, settings.board_every if isinstance(e, limits.Challenged) else settings.min_pause)
            continue
        if text or (page and page.hints.get("country")):
            ok = True
            break
    with pool.connection() as conn:
        if ok:
            tagging.save_text(conn, job["id"], text, now)
            if page:
                tagging.save_page(conn, job["id"], page, now)
            tagging.tag_safely(conn, job["id"])
            conn.execute(  # its country or text is still missing: count the try, or it's asked forever
                "UPDATE jobs SET describe_tries = least(describe_tries + 1, %(most)s), "
                "describe_after = CASE WHEN describe_tries + 1 >= %(most)s THEN %(later)s ELSE describe_after END "
                "WHERE id = %(id)s AND (country_check <> 'ok' OR NOT has_text)",
                {"id": job["id"], "most": settings.describe_tries, "later": now + settings.describe_again},
            )
            _settle(conn, job["id"], now, settings)
        elif wait:  # try again after the host's pause, without using up one of the job's tries
            conn.execute("UPDATE jobs SET describe_after = %s WHERE id = %s", (now + wait, job["id"]))
        else:
            tries = min(job["describe_tries"] + 1, settings.describe_tries) if describers else settings.describe_tries
            gave_up = tries == settings.describe_tries
            counted = conn.execute(  # not if a board has just given it new tries (save.py), which clears describe_after
                "UPDATE jobs SET describe_tries = %s, describe_after = %s WHERE id = %s AND describe_after IS NOT NULL",
                (tries, now + (settings.describe_again if gave_up else timedelta(hours=2**tries)), job["id"]),
            ).rowcount
            if counted and gave_up:  # the page won't say: decide without it
                _settle(conn, job["id"], now, settings)
    return ok


def _settle(conn: Connection, job_id: int, now: datetime, settings: Settings) -> None:
    """Keep or drop the job on what is now known, and show it if it may be shown."""
    if scoping.settle(conn, job_id, now, settings.describe_tries):
        save.refresh_public(conn, job_id)
