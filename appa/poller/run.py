"""The poll loop: pick the sources that are due, read them on a bounded thread pool, save what they return,
then check links directly and rebuild the search word list. Posting text and re-tagging have a thread of their
own, so they keep going while a long backlog of sources is read, and so do the rows résumés are matched with.

Every source has its own clock (`sources.next_poll_at`, `poll_every`). Picking a source leases it (pushes
next_poll_at forward) inside a SKIP LOCKED update, so several poller processes never read the same source at
once. A failed read is retried a couple of times with backoff; failures in a row push the next read further
out, and after `disable_after` of them the source is set aside and re-probed weekly. A read refused because its
host is paused isn't a failure: it waits for the end of the pause. Every read is recorded in poll_runs with its
counts and an error class (never a response body).
"""

from __future__ import annotations

import json
import logging
import os
import random
import re
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import ValidationError

from appa import feeds
from appa.feeds import FeedOptions, Listing
from appa.match import model
from appa.poller import checks, describe, limits, matching, naming, pointing, save, scoping, sources, tagging
from appa.poller.config import CAP_MARGIN, READ_CAPS, Settings
from appa.sources import http

log = logging.getLogger(__name__)

_CONTACT = re.compile(r"^(https://[A-Za-z0-9.-]+(/[A-Za-z0-9._~/-]*)?|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})$")


def _workday_reader():
    """Workday's read(slug, opts) -> Read(listings, complete), when the feed offers it (else None)."""
    try:
        from appa.feeds.boards import workday
    except ImportError:
        return None
    return getattr(workday, "read", None)


def _quietly(work: Callable, failed, *args):
    """Run one queue item; a database or other error is logged (its class only) and gives `failed`, so one
    bad item never stops the poll loop."""
    try:
        return work(*args)
    except Exception as e:
        log.warning("%s failed: %s", work.__name__, type(e).__name__)
        return failed


# Error classes that say nothing about the source itself: its host is left alone for a while (limits.py).
HOST_WAITS = ("paused", "challenge", "http_429")


class Skipped(Exception):
    """The source can't be read in this process (its API key isn't set)."""


def set_user_agent(contact: str | None) -> str:
    """Identify as a generic bot with a contact (a https URL or an address). Raises ValueError when the contact
    is missing or malformed. Returns the User-Agent."""
    contact = (contact or "").strip()
    if not contact:
        raise ValueError(
            "CRAWLER_CONTACT is not set: set it to a contact page (https://...) or a project address that site "
            "owners can reach about the crawler (never a personal email)"
        )
    if len(contact) > 200 or not _CONTACT.match(contact):
        raise ValueError("CRAWLER_CONTACT must be a https:// URL or an email address")
    agent = f"appa-jobs-bot/0.1 (+{contact})"
    http.HEADERS["User-Agent"] = agent
    return agent


def error_class(e: BaseException) -> str:
    """A short, body-free name for what went wrong (stored in poll_runs and sources.last_error)."""
    if isinstance(e, limits.Challenged):
        return "challenge"
    if isinstance(e, limits.HostPaused):
        return "paused"
    if isinstance(e, http.NoAddress):
        return "no_address"
    if isinstance(e, http.BlockedURL):
        return "blocked"
    if isinstance(e, httpx.HTTPStatusError):
        return f"http_{e.response.status_code}"
    if isinstance(e, httpx.TimeoutException):
        return "timeout"
    if isinstance(e, httpx.TransportError):
        return "network"
    if isinstance(e, (json.JSONDecodeError, ValidationError, ValueError, KeyError, TypeError)):
        return "parse"
    return "error"


def transient(cls: str) -> bool:
    """Whether a failure of this class is worth retrying right away."""
    return cls in ("timeout", "network") or (cls.startswith("http_5"))


def _configure(conn: psycopg.Connection) -> None:
    """Every poller connection gets a statement timeout."""
    conn.execute("SET statement_timeout = '60s'")
    conn.commit()


class Poller:
    """Reads sources and saves jobs, as appa_poller."""

    def __init__(
        self,
        dsn: str,
        settings: Settings | None = None,
        clock: Callable[[], datetime] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        """Open a pool to the database at `dsn`; `clock` and `sleep` are swappable for tests."""
        self.settings = settings or Settings()
        self.clock = clock or (lambda: datetime.now(UTC))
        self.sleep = sleep
        self.pool = ConnectionPool(
            dsn,
            min_size=1,
            max_size=self.settings.workers * 2 + 2,  # source readers, text readers, and the two loops
            timeout=30,
            kwargs={"row_factory": dict_row, "connect_timeout": 5, "application_name": "appa-poller"},
            configure=_configure,
            open=True,
        )
        self.limiter = limits.Limiter(self.pool, self.settings)
        self.transport = limits.install(self.limiter)
        self._words_at: datetime | None = None
        self._points_done_at: datetime | None = None
        self._matched_at: datetime | None = None
        self._swept_at: datetime | None = None

    def close(self) -> None:
        """Put the HTTP transport back and close the pool."""
        limits.uninstall(self.transport)
        self.pool.close()

    def __enter__(self) -> Poller:
        """Use as a context manager."""
        return self

    def __exit__(self, *exc) -> None:
        """Close on the way out."""
        self.close()

    # ---- sources ------------------------------------------------------------------------------------------

    def sync(self) -> int:
        """Make sources' public_use follow the feeds, and recompute who may see the affected jobs."""
        with self.pool.connection() as conn:
            changed = sources.sync_public_use(conn)
            jobs = conn.execute(
                "SELECT DISTINCT job_id FROM job_sightings WHERE source_id = ANY(%s)", (changed,)
            ).fetchall()
            for r in jobs:
                save.refresh_public(conn, r["job_id"])
        return len(changed)

    def pick(self, limit: int | None = None, kind: str | None = None) -> list[dict]:
        """Lease up to `limit` due sources (enabled ones, plus set-aside ones due a re-probe)."""
        s = self.settings
        now = self.clock()
        with self.pool.connection() as conn:
            return conn.execute(
                """
                UPDATE sources SET next_poll_at = %(lease_until)s
                WHERE id IN (
                  SELECT id FROM sources
                  WHERE next_poll_at <= %(now)s AND (enabled OR failures >= %(disable_after)s)
                    AND (%(kind)s::text IS NULL OR kind = %(kind)s)
                  ORDER BY next_poll_at, id LIMIT %(n)s FOR UPDATE SKIP LOCKED)
                RETURNING *
                """,
                {
                    "now": now,
                    "lease_until": now + s.lease,
                    "disable_after": s.disable_after,
                    "kind": kind,
                    "n": min(limit or s.batch, s.batch),
                },
            ).fetchall()

    # ---- one read -----------------------------------------------------------------------------------------

    def fetch(self, source: dict) -> tuple[list[Listing], bool]:
        """Read one source (with retries); returns its listings and whether the read was complete."""
        s = self.settings
        reached_end = [True]  # whether the feed itself says paging reached the end of the board
        if source["kind"] == "board":
            feed = feeds.boards_registry().get(source["name"])
            if feed is None:
                raise Skipped("no such board feed")
            reader = _workday_reader() if source["name"] == "workday" else None

            def call():
                """Read the company's board."""
                opts = FeedOptions(queries=(), max_results=s.max_results)
                dated = source["name"] == "eightfold"  # every posting has its exact date
                if reader is None and not dated:
                    return feed.fetch(source["slug"], opts)
                came: list[Listing] = []
                try:
                    if reader is None:
                        return feed.fetch(source["slug"], opts, out=came)
                    got = reader(source["slug"], opts, out=came)
                except limits.HostPaused as e:  # refused on a later page: the newest postings are in
                    if not came or not (source["backfilled"] or dated):  # (a first read must know which are old)
                        raise
                    reached_end[0], source["cut"] = False, error_class(e)
                    return came
                reached_end[0] = bool(got.complete)
                return got.listings
        else:
            feed = feeds.lists_registry().get(source["name"])
            if feed is None:
                raise Skipped("no such list feed")
            if any(not os.environ.get(v) for v in ((feed.key_env,) if feed.key_env else ()) + feed.extra_env):
                raise Skipped("api key not set")

            def call():
                """Read the list."""
                return feed.fetch(FeedOptions(max_results=s.max_results))

        pauses, first = list(s.retry_pauses), None
        while True:
            limits.start_read()
            try:
                listings = [x for x in call() if isinstance(x, Listing)]
                break
            except Exception as e:
                if first and isinstance(e, limits.HostPaused):
                    raise first from e  # the site was held for this read's own first try: that failure is the news
                if not pauses or not transient(error_class(e)):
                    raise
                first = first or e
                self.sleep(pauses.pop(0) * random.uniform(0.8, 1.2))
        complete = (
            source["complete"]
            and source["kind"] == "board"
            and reached_end[0]
            and not limits.read_had_errors()
            and len(listings) < s.max_results
            and len(listings) < READ_CAPS.get(source["name"], s.max_results + 1) * CAP_MARGIN
        )
        return [naming.named(x, source) for x in listings[: s.max_results]], complete

    def run_source(self, source: dict) -> dict | None:
        """Read and save one source, record the run, and set its next read time. Returns the run's counts."""
        started = self.clock()
        try:
            listings, complete = self.fetch(source)
        except Skipped:
            with self.pool.connection() as conn:
                conn.execute(
                    "UPDATE sources SET next_poll_at = %s WHERE id = %s", (started + source["poll_every"], source["id"])
                )
            return None
        except Exception as e:  # any failure of one source is recorded, never fatal to the loop
            return self._failed(source, started, error_class(e), limits.left_after(self.limiter, e))
        try:
            saved = self._save(source, started, listings, complete)
        except Exception as e:
            log.exception("saving %s/%s failed", source["name"], source["slug"])
            return self._failed(source, started, "save_" + error_class(e))
        run = {"seen": saved.seen, "new": saved.new, "closed": saved.closed}
        return {**run, "source": source["id"], "ok": True, "discovered": saved.discovered, "low": saved.low}

    def _save(self, source: dict, started: datetime, listings: list[Listing], complete: bool) -> save.Saved:
        """save_read, the source's new state and its poll_runs row in one transaction (a crash leaves none of
        them), retried once if it deadlocks with another poller."""
        for attempt in range(2):
            try:
                with self.pool.connection() as conn:
                    now = self.clock()
                    saved = save.save_read(conn, source, listings, now, complete, self.settings)
                    jitter = source["poll_every"] * random.uniform(0, 0.05)
                    conn.execute(
                        """
                        UPDATE sources SET failures = 0, enabled = true, next_poll_at = %(next)s,
                          last_ok_at = CASE WHEN %(cut)s::text IS NULL THEN %(now)s ELSE last_ok_at END,
                          last_error = %(cut)s WHERE id = %(id)s
                        """,  # after a read that was cut short, the next still has old postings to find (is_backfill)
                        {
                            "next": now + source["poll_every"] + jitter,
                            "cut": source.get("cut"),
                            "now": now,
                            "id": source["id"],
                        },
                    )
                    run = {"seen": saved.seen, "new": saved.new, "closed": saved.closed}
                    self._record(conn, source, started, now, True, run, None)
                    return saved
            except psycopg.errors.DeadlockDetected:
                if attempt:
                    raise
        raise AssertionError("unreachable")

    def _failed(self, source: dict, started: datetime, cls: str, left: float = 0) -> dict:
        """Record a failed read and schedule the next try: when the host's pause ends, `left` seconds from now, or
        with backoff (set aside after many failures). A source that met a browser check waits at least its usual time:
        if only some of a host's boards show it, another asks first and finds the host open."""
        s = self.settings
        now = self.clock()
        failures = source["failures"] + (0 if cls in HOST_WAITS else 1)
        enabled = source["enabled"] and failures < s.disable_after
        if failures >= s.disable_after:  # set aside: re-probed weekly, even when the host was only paused
            wait = s.reprobe_every
        elif cls in HOST_WAITS:
            wait = timedelta(seconds=left)
            if cls == "challenge":
                wait = max(wait, source["poll_every"])
            wait += s.pause_spread * random.random()
        else:
            wait = min(source["poll_every"] * 2 ** (failures - 1), s.max_backoff)
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE sources SET failures = %s, enabled = %s, next_poll_at = %s, "  # (paused: it wasn't asked)
                "last_error = CASE WHEN %s = 'paused' AND last_error = 'challenge' THEN last_error ELSE %s END "
                "WHERE id = %s",
                (failures, enabled, now + wait, cls, cls, source["id"]),
            )
            self._record(conn, source, started, now, False, {}, cls)
        log.info("read of %s/%s failed: %s", source["name"], source["slug"], cls)
        return {"source": source["id"], "ok": False, "error": cls, "seen": 0, "new": 0, "closed": 0}

    @staticmethod
    def _record(conn, source: dict, started: datetime, finished: datetime, ok: bool, run: dict, error) -> None:
        """One poll_runs row."""
        conn.execute(
            """
            INSERT INTO poll_runs (source_id, started_at, finished_at, ok, seen, new, closed, error)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (source["id"], started, finished, ok, run.get("seen"), run.get("new"), run.get("closed"), error),
        )

    # ---- queues -------------------------------------------------------------------------------------------

    def describe_queue(self) -> int:
        """Fetch posting text for one batch of jobs that have none; returns how many got text."""
        now = self.clock()
        jobs = describe.due(self.pool, self.settings, now)
        with ThreadPoolExecutor(self.settings.workers) as ex:
            return sum(ex.map(lambda j: _quietly(describe.describe_one, False, self.pool, j, self.settings, now), jobs))

    def retag(self) -> int:
        """Re-tag one batch of jobs tagged by older rules, dropping those appa no longer keeps; returns how many."""
        now, tries = self.clock(), self.settings.describe_tries

        def settle(job_id: int) -> None:
            """Keep or drop a job by its new tags, and show it if it may be shown."""
            if scoping.settle(conn, job_id, now, tries):
                save.refresh_public(conn, job_id)

        with self.pool.connection() as conn:
            return tagging.retag(conn, self.settings.retag_batch, settle)

    def drop_senior(self) -> int:
        """Drop one batch of jobs whose saved level appa no longer keeps; returns how many."""
        with self.pool.connection() as conn:
            return scoping.drop_senior(conn, self.settings.drop_batch, self.clock())

    def pick_points(self) -> int:
        """Pick the main points of one batch of postings; returns how many. Finding out that none is left reads the
        whole jobs table, so after a batch that isn't full it rests for `points_rest`."""
        now = self.clock()
        if self._points_done_at and now - self._points_done_at < self.settings.points_rest:
            return 0
        with self.pool.connection() as conn:
            done = pointing.fill(conn, self.settings.points_batch)
        self._points_done_at = now if done < self.settings.points_batch else None
        return done

    def match_jobs(self, reader: model.Model | None) -> int:
        """Write the résumé-matching rows of one batch of jobs, then have the language model read a few; returns how
        many it moved on. Like the points queue, it looks for jobs without a row at most every `match_rest`, and
        every `match_sweep` for rows whose job is gone."""
        now, done = self.clock(), 0
        if not self._swept_at or now - self._swept_at >= self.settings.match_sweep:
            with self.pool.connection() as conn:
                matching.forget(conn)
            self._swept_at = now
        if not self._matched_at or now - self._matched_at >= self.settings.match_rest:
            with self.pool.connection() as conn:
                done = matching.fill(conn, self.settings.match_batch)
            self._matched_at = now if done < self.settings.match_batch else None
            if done == self.settings.match_batch:
                return done  # every job gets its words before the slow part: the website waits for them
        if reader is None:
            return done
        titles = matching.read_titles(self.pool, reader, self.settings.title_batch)
        if titles == self.settings.title_batch:
            return done + titles  # they are quick and say the most, so all of them come before the postings
        return done + titles + matching.read(self.pool, reader, self.settings.read_batch)

    def _match_loop(self, stop: threading.Event) -> None:
        """Keep the matching rows up to date until told to stop. The model needs a lot of the processor, so this has a
        thread of its own, which gives way to the others."""
        if hasattr(os, "setpriority") and sys.platform == "linux":  # there a thread has its own priority
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 15)
        reader = _quietly(model.load, None)
        if reader is None:
            log.warning("the language model isn't in %s: résumés are matched by words and titles alone", model.folder())
        while not stop.is_set():
            if not _quietly(self.match_jobs, 0, reader):
                stop.wait(self.settings.idle_sleep)

    def work_queues(self) -> int:
        """One pass of the text, points and re-tag queues; returns how many jobs it moved on. While jobs of levels
        appa no longer keeps are left, only those are dropped: nothing is spent on them."""
        if dropped := _quietly(self.drop_senior, 0):
            return dropped
        return _quietly(self.describe_queue, 0) + _quietly(self.pick_points, 0) + _quietly(self.retag, 0)

    def _queue_loop(self, stop: threading.Event) -> None:
        """Work the queues until told to stop, resting only when a pass gets nothing done."""
        while not stop.is_set():
            if not self.work_queues():
                stop.wait(self.settings.idle_sleep)

    def check_links(self) -> dict:
        """Directly check a batch of jobs no complete source vouches for, and close long-silent ones."""
        now = self.clock()
        jobs = checks.due(self.pool, self.settings, now)
        with ThreadPoolExecutor(self.settings.workers) as ex:
            results = list(ex.map(lambda j: _quietly(checks.check_one, "unknown", self.pool, j, now), jobs))
        with self.pool.connection() as conn:
            scoping.forget(conn, now)
        return {
            "checked": len(results) - results.count("later"),
            "closed": results.count("closed"),
            "stale": checks.close_stale(self.pool, now),
        }

    def refresh_words(self, force: bool = False) -> bool:
        """Rebuild the search word list (appa.search.refresh_words), at most every `words_every`."""
        now = self.clock()
        if not force and self._words_at and now - self._words_at < self.settings.words_every:
            return False
        try:
            from appa.search import refresh_words
        except (ImportError, AttributeError):
            return False
        self._words_at = now
        try:
            with self.pool.connection() as conn:
                refresh_words(conn)
        except Exception as e:  # the word list is a convenience; a failure must not stop polling
            log.warning("refresh_words failed: %s", type(e).__name__)
            return False
        return True

    # ---- the loop -----------------------------------------------------------------------------------------

    def round(
        self,
        limit: int | None = None,
        kind: str | None = None,
        max_time: timedelta | None = None,
        queues: bool = True,
    ) -> list[dict]:
        """Read every source due now (up to `limit`, and for at most `max_time`), then work the text and re-tag
        queues once (unless `queues` is off) and check links. Returns the reads' counts."""
        results: list[dict] = []
        started = time.monotonic()
        with ThreadPoolExecutor(self.settings.workers) as ex:
            while limit is None or len(results) < limit:
                picked = self.pick(None if limit is None else limit - len(results), kind)
                if not picked:
                    break
                results += [r for r in ex.map(self.run_source, picked) if r is not None]
                if max_time is not None and time.monotonic() - started >= max_time.total_seconds():
                    break  # a long backlog of reads must not starve the link checks and the word list
        if results:
            self.refresh_words()
        if queues:
            self.work_queues()
        self.check_links()
        return results

    def loop(self, once: bool = False, limit: int | None = None, kind: str | None = None) -> list[dict]:
        """Poll until stopped (or one round with once=True); returns the last round's counts."""
        self.sync()
        if once:
            return self.round(limit, kind)
        # Posting text and re-tagging run beside the reads, not between them: during a big backlog a round lasts
        # words_every, and a batch per round would leave most jobs tagged from their title alone for days.
        stop = threading.Event()
        beside = [
            threading.Thread(target=loop, args=(stop,), name=name, daemon=True)
            for name, loop in (("queues", self._queue_loop), ("match", self._match_loop))
        ]
        for thread in beside:
            thread.start()
        try:
            while True:
                if not self.round(limit, kind, self.settings.words_every, queues=False):
                    self.sleep(self.settings.idle_sleep)
        finally:
            stop.set()
            for thread in beside:
                thread.join(timeout=30)
