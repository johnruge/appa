"""Saving one read of a source: jobs, sightings, text, tags, who may see them, and which jobs closed.

The rules (docs/board-spec.md, "Dropped, reposted and closed"):
- `dropped_at` is set once, when a job is first seen: the ATS's own posted time if it is within 3 days
  before that, else the time we first saw it. A source's first good read, or its first after more than
  24 h of failures, is a backfill: its new jobs take the board's own posted time (so the board can show
  the last 3 months from day one), or NULL when the board gives none (browsable, outside every window).
  List sources' dates never count. `posted_at` (boards only) is never after `first_seen_at`.
- A job whose source gives a posted date older than `Settings.max_age` (90 days) is skipped: never saved,
  and an existing copy gets no sighting, so complete reads close it. Jobs with no date are kept.
- A listing that isn't a U.S. job for people starting out is never saved (appa/poller/scoping.py), and a saved
  job that turns out not to be one is deleted.
- A job is shown only once its own text is read and its country is settled (refresh_public).
- A new job with the same company, title and location as one closed in the last 30 days is a repost.
- A complete read (a board that answered every request, under its row cap) that lacks a job marks it
  missing; missing from 2 complete reads at least 24 h apart closes it. A read with under half the last
  count closes nothing, until 3 such reads in a row make it the new normal. A complete source seeing a
  job again reopens it. Lists never close or reopen jobs (their copies go stale); weekly direct checks
  of the job's own link handle list-only jobs (appa/poller/checks.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from psycopg import Connection
from psycopg.types.json import Jsonb

from appa.core import normalize
from appa.feeds import Listing
from appa.poller import naming, publish, scoping, sources, tagging
from appa.poller.config import Settings

DROP_WINDOW = timedelta(days=3)
BACKFILL_AFTER = timedelta(hours=24)
CLOSE_AFTER = timedelta(hours=24)
REPOST_WINDOW = timedelta(days=30)
LOW_READS_ACCEPTED = 3


@dataclass
class Saved:
    """What one read changed."""

    seen: int = 0
    new: int = 0
    closed: int = 0
    discovered: int = 0
    low: bool = False  # the read had far fewer jobs than usual, so it closed nothing
    backfill: bool = False


def is_backfill(source: dict, now: datetime) -> bool:
    """Whether this read's new jobs are old ones we're only now seeing: the source's first good read, or its
    first after more than 24 h of failures. Reads refused because the host was paused count as failures here
    (they don't add to `failures`, but they leave last_error set)."""
    if not source["backfilled"]:
        return True
    last_ok = source["last_ok_at"]
    failing = bool(source["failures"] or source["last_error"])
    return failing and (last_ok is None or last_ok < now - BACKFILL_AFTER)


POSTED_HOUR = time(12)  # boards give a day, not a time; noon UTC is that same day in the Americas, Europe and Asia


def posted_time(day: date | None, now: datetime) -> datetime | None:
    """The ATS's posted day as a time (noon UTC, so "jobs on Dec 26" in New York finds it), never later than now."""
    if day is None:
        return None
    return min(datetime.combine(day, POSTED_HOUR, tzinfo=UTC), now)


def _dedupe(listings: list[Listing]) -> list[Listing]:
    """One listing per job key (the first wins), in key order so concurrent saves lock rows in the same order."""
    out: dict[str, Listing] = {}
    for x in listings:
        out.setdefault(x.key, x)
    return [out[k] for k in sorted(out)]


def _insert(
    conn: Connection, source: dict, x: Listing, now: datetime, backfill: bool, passed: scoping.Passed | None
) -> int | None:
    """Insert a job first seen now; returns its id, or None if another process inserted it first. A job that was
    left out before (`passed`) isn't new: it takes the board's date, or the day it was first left out."""
    is_board = source["kind"] == "board"
    posted = posted_time(x.posted_at, now) if is_board else None
    if passed:
        dropped = posted or min(passed.first_seen_at, now)
    elif backfill:
        dropped = posted  # the board's own date for jobs already up; None when it gives none
    elif posted is not None and posted >= now - DROP_WINDOW:
        dropped = posted
    else:
        dropped = now
    company_norm, title_norm = normalize.company(x.company), normalize.search_text(x.title)
    prior = conn.execute(
        """
        SELECT id FROM jobs WHERE company_norm = %s AND title_norm = %s AND location = %s
          AND closed_at IS NOT NULL AND closed_at >= %s
        ORDER BY closed_at DESC LIMIT 1
        """,
        (company_norm, title_norm, x.location, now - REPOST_WINDOW),
    ).fetchone()
    ats = x.ats if x.ats != "unknown" else (source["name"] if is_board else "unknown")
    row = conn.execute(
        """
        INSERT INTO jobs (key, company, company_norm, title, title_norm, location, url, ats, ats_job_id,
                          posted_at, first_seen_at, dropped_at, last_seen_at, repost_of, updated_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (key) DO NOTHING
        RETURNING id
        """,
        (
            x.key, x.company, company_norm, x.title, title_norm, x.location, x.url, ats[:40], x.ats_job_id,
            posted, now, dropped, now, prior["id"] if prior else None, now,
        ),
    ).fetchone()  # fmt: skip
    return row["id"] if row else None


_SAVED = """
    SELECT id, company, url, title, location, posted_at, first_seen_at, ats_job_id FROM jobs WHERE key = %s FOR UPDATE
"""


def _update(conn: Connection, source: dict, x: Listing, job: dict, now: datetime) -> bool:
    """Note that an existing job was seen again, and take better facts when this source has them. Returns
    whether the title or location changed (the tags read both)."""
    is_board = source["kind"] == "board"
    fields: dict[str, object] = {"last_seen_at": now, "updated_at": now}
    if source["complete"]:  # a source that lists everything vouches the job is open
        fields.update(missing_since=None, missing_reads=0, closed_at=None)
    if is_board:
        if job["posted_at"] is None and x.posted_at:
            fields["posted_at"] = min(posted_time(x.posted_at, now), job["first_seen_at"])
        # The employer's own wording wins; "2 Locations" doesn't replace the places the job's page named.
        location = job["location"] if tagging.COUNT_ONLY.match(x.location) and job["location"] else x.location
        if (x.title, location) != (job["title"], job["location"]):
            fields.update(title=x.title, title_norm=normalize.search_text(x.title), location=location)
        old = job["company"]
        if x.company != old and (old == naming.NOT_NAMED or naming.placeholder(old, source)):  # saved under a code
            fields.update(company=x.company, company_norm=normalize.company(x.company))
        if x.ats_job_id and not job["ats_job_id"]:
            fields["ats_job_id"] = x.ats_job_id
    board = source["name"] if is_board else None
    if not publish.employer_link(job["url"]) and publish.employer_link(x.url, board):
        fields["url"] = x.url
    _set(conn, job["id"], fields)
    return "title" in fields


def _set(conn: Connection, job_id: int, fields: dict[str, object]) -> None:
    """UPDATE jobs SET the given columns (names from this module only, as identifiers) for one job."""
    from psycopg import sql

    names = list(fields)
    conn.execute(
        sql.SQL("UPDATE jobs SET {} WHERE id = %s").format(
            sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(n)) for n in names)
        ),
        (*[fields[n] for n in names], job_id),
    )


def save_job(
    conn: Connection,
    source: dict,
    x: Listing,
    now: datetime,
    backfill: bool,
    settings: Settings,
    passed: scoping.Passed | None = None,
) -> tuple[int | None, bool]:
    """Save one listing as a job plus this source's sighting of it; returns (job id, whether it is new). The id is
    None when the job isn't one appa keeps."""
    job = conn.execute(
        _SAVED,
        (x.key,),
    ).fetchone()
    inserted = retag = False
    if job is None:
        if not scoping.fits(conn, source, x, now):
            return None, False
        if passed:
            conn.execute("DELETE FROM passed_over WHERE key = %s", (x.key,))
        job_id = _insert(conn, source, x, now, backfill, passed)
        if job_id is not None:
            inserted = True
        else:  # another poller inserted it a moment ago
            job = conn.execute(
                _SAVED,
                (x.key,),
            ).fetchone()
    if job is not None:
        job_id = job["id"]
        retag = _update(conn, source, x, job, now)
        old = conn.execute(
            "SELECT hints, url FROM job_sightings WHERE job_id = %s AND source_id = %s", (job_id, source["id"])
        ).fetchone()
        retag = retag or old is None or (old["hints"] or {}) != (x.hints or {})  # new or changed labels
        if old and old["url"] != x.url and source["kind"] == "board":  # the link it gave before may never have opened
            conn.execute(
                "UPDATE jobs SET url = %s, describe_tries = 0, describe_after = NULL "
                "WHERE id = %s AND url = %s AND NOT has_text",
                (x.url, job_id, old["url"]),
            )
        if old is None and source["kind"] == "board":  # it may get the text that the lists with this job couldn't
            conn.execute(
                "UPDATE jobs SET describe_tries = 0, describe_after = NULL WHERE id = %s AND NOT has_text", (job_id,)
            )
    conn.execute(
        """
        INSERT INTO job_sightings (job_id, source_id, url, hints, digest, first_seen_at, last_seen_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (job_id, source_id) DO UPDATE SET url = EXCLUDED.url, hints = EXCLUDED.hints,
          digest = EXCLUDED.digest, last_seen_at = EXCLUDED.last_seen_at
        """,
        (job_id, source["id"], x.url, Jsonb(x.hints), scoping.digest(x), now, now),
    )
    changed = tagging.save_text(conn, job_id, tagging.visible_text(x.description), now)
    if inserted or changed or retag:
        tagging.tag_safely(conn, job_id)
        if not scoping.settle(conn, job_id, now, settings.describe_tries):
            return None, False
    refresh_public(conn, job_id)
    return job_id, inserted


def refresh_public(conn: Connection, job_id: int) -> bool:
    """Recompute whether the job is shown and store it; returns the answer. A job that may be shown (publish.py) is
    `public` once its own text is read and its country is settled. Until then it is `waiting`: hidden, and first in
    the describe queue."""
    rows = conn.execute(
        """
        SELECT s.public_use, s.kind, s.name, js.url FROM job_sightings js JOIN sources s ON s.id = js.source_id
        WHERE js.job_id = %s
        """,
        (job_id,),
    ).fetchall()
    job = conn.execute("SELECT url, has_text, country_check FROM jobs WHERE id = %s", (job_id,)).fetchone()
    if not job:
        return False
    sightings = [(r["public_use"], r["url"], r["name"] if r["kind"] == "board" else None) for r in rows]
    may_show = (
        publish.showable(sightings)
        and not publish.is_aggregator(job["url"])
        and not publish.internal_workday(job["url"])
    )
    is_read = job["has_text"] and job["country_check"] == "ok"
    public, waiting = may_show and is_read, may_show and not is_read
    conn.execute(
        "UPDATE jobs SET public = %s, waiting = %s WHERE id = %s AND (public, waiting) <> (%s, %s)",
        (public, waiting, job_id, public, waiting),
    )
    return public


def _close_missing(conn: Connection, source: dict, now: datetime) -> int:
    """Mark open jobs this complete read didn't list as missing, closing those missing from 2 complete reads
    at least 24 h apart; returns how many closed. A job still listed by another complete source in the last
    24 h isn't missing."""
    rows = conn.execute(
        """
        UPDATE jobs j SET
          missing_reads = j.missing_reads + 1,
          missing_since = coalesce(j.missing_since, %(now)s),
          closed_at = CASE WHEN j.missing_reads + 1 >= 2 AND coalesce(j.missing_since, %(now)s) <= %(cutoff)s
                           THEN %(now)s END,
          updated_at = %(now)s
        WHERE j.closed_at IS NULL AND j.id IN (
          SELECT js.job_id FROM job_sightings js
          WHERE js.source_id = %(source)s AND js.last_seen_at < %(now)s
            AND NOT EXISTS (
              SELECT 1 FROM job_sightings o JOIN sources os ON os.id = o.source_id
              WHERE o.job_id = js.job_id AND o.source_id <> %(source)s AND os.complete
                AND o.last_seen_at > %(now)s - interval '24 hours'))
        RETURNING j.closed_at IS NOT NULL AS closed
        """,
        {"now": now, "cutoff": now - CLOSE_AFTER, "source": source["id"]},
    ).fetchall()
    return sum(1 for r in rows if r["closed"])


def too_old(x: Listing, now: datetime, settings: Settings) -> bool:
    """True when the listing's own posted date is older than the board keeps (Settings.max_age)."""
    return x.posted_at is not None and x.posted_at < (now - settings.max_age).date()


def save_read(
    conn: Connection, source: dict, listings: list[Listing], now: datetime, complete: bool, settings: Settings
) -> Saved:
    """Save everything one read of a source returned, and close what a complete read no longer lists. Also
    updates the source's counts (last_count, low_reads, backfilled); the caller records the run."""
    rows = _dedupe(listings)
    # `seen` counts every row the source listed, old ones too: the low-read check compares board sizes.
    out = Saved(seen=len(rows), backfill=is_backfill(source, now))
    scoping.count_board(conn, source, rows)
    skip, again = scoping.known(conn, source, rows, now)
    for x in rows:
        if x.key in skip or too_old(x, now, settings):
            continue
        _, inserted = save_job(conn, source, x, now, out.backfill, settings, again.get(x.key))
        out.new += inserted
    last, low_reads = source["last_count"], 0
    cut_short = bool(last and out.seen < last and source["complete"] and not complete)
    if cut_short and out.seen < last / 2:
        # A read cut short (an error, a page cap) says nothing about the board's real size: it neither counts
        # toward the new normal nor replaces the usual count.
        out.low, low_reads = True, source["low_reads"]
    elif last and out.seen < last / 2:
        low_reads = source["low_reads"] + 1
        if low_reads < LOW_READS_ACCEPTED:
            out.low = True
        else:
            low_reads = 0  # the third low read in a row: this is the board's new size
    if complete and source["complete"] and not out.low:
        out.closed = _close_missing(conn, source, now)
    if source["kind"] == "list":
        out.discovered = sources.add_boards(conn, sources.discovered(rows), settings)
    conn.execute(
        "UPDATE sources SET last_count = %s, low_reads = %s, backfilled = true WHERE id = %s",
        (last if out.low or cut_short else out.seen, low_reads, source["id"]),
    )
    return out
