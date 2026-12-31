"""POST /api/match: the public jobs that fit a résumé, best first, under the same filters as /api/jobs.

The body is {"resume": text, "want": text}, either may be empty. The page takes out what looks like the name, contact
details, schools and dates before sending it. Here the text is used to work out the list and dropped: it is never
written to the database, a file or a log. What was worked out from it (its separate words and how often each is used,
the model's numbers, the list of jobs) stays in memory for at most 5 minutes under a hash of the text, so that the next page of the
list is quick.

Every public job's match row is kept in memory, brought up to date every REFRESH seconds. Which jobs may be shown is
asked of the database each time, so a job that closed or was hidden never appears.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

import numpy as np
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from appa.match import board, model, wish, words
from appa.search import BadQuery, Query, engine
from appa.store import db
from appa.web import replies

log = logging.getLogger("appa.web")

MAX_BODY = 16 * 1024  # bytes; Caddy stops longer ones too
MAX_RESUME = 12_000  # characters
MAX_WANT = 200
REFRESH = 60  # seconds between looks for new and changed rows
OVERLAP = timedelta(minutes=2)  # rows are asked for again from this long before the last one, in case one came late
SWEEP = 3600  # seconds between looks for rows that are gone
CHUNK = 2000  # rows per query
RECENT = 240  # seconds a list is remembered; it is gone at the next REFRESH after that
MOSTLY = 0.8  # matching starts once this share of the open jobs is loaded
WAITING = 8  # matches that may wait for their turn; one runs at a time, as there is one processor core

_LEVELS = list(board.SUITS)
_SUITS = np.array([0.0, *board.SUITS.values()])

_CHANGED = """
    SELECT job_id, kin, terms, counts, vec, title_vec, changed_at FROM job_match
    WHERE (changed_at, job_id) > (%s, %s) ORDER BY changed_at, job_id LIMIT %s
"""


class Keeper:
    """The board in memory, and the thread that keeps it up to date."""

    def __init__(self):
        """Empty until start() or refresh()."""
        self.board = board.Board()
        self.model: model.Model | None = None
        self.ready = False
        self._last = datetime(2000, 1, 1, tzinfo=UTC)
        self._swept = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Load everything and keep it up to date, in the background."""
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="match", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the thread."""
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        """Refresh until stopped; a failure is logged and tried again."""
        try:
            self.model = model.load()
        except Exception as exc:  # words and titles still work without it
            log.error("the language model didn't load: %s", type(exc).__name__)
        while not self._stop.is_set():
            forget_old()
            try:
                self.refresh()
            except Exception as exc:  # most likely the database is starting; the next try is soon
                log.warning("reading the match rows failed: %s", type(exc).__name__)
            self._stop.wait(REFRESH if self.ready else 5)

    def refresh(self) -> None:
        """Read the rows that are new or changed since the last look, and now and then forget the ones that are gone."""
        when, job_id = self._last - OVERLAP, 0
        while not self._stop.is_set():
            with db.connect() as conn:
                rows = conn.execute(_CHANGED, (when, job_id, CHUNK)).fetchall()
            if rows:
                when, job_id = rows[-1]["changed_at"], rows[-1]["job_id"]
                self.board.put(
                    [board.Row(r["job_id"], r["kin"], r["terms"], r["counts"], r["vec"], r["title_vec"]) for r in rows]
                )
            if len(rows) < CHUNK:
                break
        self._last = max(self._last, when)
        if time.monotonic() - self._swept > SWEEP:
            with db.connect() as conn:
                there = conn.execute("SELECT string_agg(int8send(job_id), ''::bytea) AS ids FROM job_match").fetchone()
            self.board.drop(self.board.ids() - set(_numbers(there["ids"]).tolist()))
            self._swept = time.monotonic()
        if not self.ready and len(self.board):  # the poller may still be writing the first rows
            with db.connect() as conn:
                jobs = conn.execute("SELECT count(*) AS n FROM jobs WHERE public AND closed_at IS NULL").fetchone()["n"]
            self.ready = len(self.board) >= MOSTLY * jobs


class _Recent:
    """What was worked out lately, by a hash of what was asked. Kept in memory only, for RECENT seconds."""

    def __init__(self, most: int):
        """Remember at most `most` things."""
        self._most, self._lock = most, threading.Lock()
        self._kept: OrderedDict[bytes, tuple[float, object]] = OrderedDict()

    def get(self, key: bytes):
        """The thing, or None."""
        self.expire()
        with self._lock:
            return self._kept.get(key, (0, None))[1]

    def expire(self) -> None:
        """Forget what is older than RECENT (the oldest are first)."""
        now = time.monotonic()
        with self._lock:
            while self._kept and next(iter(self._kept.values()))[0] < now:
                self._kept.popitem(last=False)

    def put(self, key: bytes, value) -> None:
        """Keep a thing."""
        with self._lock:
            self._kept.pop(key, None)
            self._kept[key] = (time.monotonic() + RECENT, value)
            while len(self._kept) > self._most:
                self._kept.popitem(last=False)


keeper = Keeper()
_people, _lists = _Recent(64), _Recent(128)


def forget_old() -> None:
    """Drop what was worked out for people more than RECENT seconds ago, also when nobody asks again."""
    _people.expire()
    _lists.expire()


_waiting = threading.BoundedSemaphore(WAITING)
_turn = threading.Lock()


def _numbers(raw: bytes | None) -> np.ndarray:
    """Job ids packed by Postgres (int8send) as an array."""
    return np.frombuffer(raw or b"", dtype=">i8").astype(np.int64)


def _hash(*parts: str) -> bytes:
    """A key that doesn't reveal what it was made from."""
    return hashlib.sha256("\0".join(parts).encode()).digest()


class NotNow(Exception):
    """Matching can't answer yet. `message` is for the person, `retry` the seconds after which to ask again."""

    def __init__(self, code: str, message: str, retry: int):
        """What to say, and when to come back."""
        super().__init__(message)
        self.code, self.message, self.retry = code, message, retry


def read_body(raw: bytes) -> tuple[str, str]:
    """(résumé, want) from the request's body; BadQuery says what to fix."""
    try:
        sent = json.loads(raw)
    except (ValueError, RecursionError):
        raise BadQuery("the request must be JSON with resume and want") from None
    return check(sent)


def check(sent: object) -> tuple[str, str]:
    """(résumé, want) from what was sent; BadQuery says what to fix."""
    if not isinstance(sent, dict) or not set(sent) <= {"resume", "want"}:
        raise BadQuery("the request must be JSON with resume and want")
    resume, want = sent.get("resume") or "", sent.get("want") or ""
    if not isinstance(resume, str) or not isinstance(want, str):
        raise BadQuery("resume and want must be text")
    resume, want = (s.encode("utf-8", "ignore").decode() for s in (resume, want))  # drops half an emoji
    if len(resume) > MAX_RESUME:
        raise BadQuery(f"resume must be at most {MAX_RESUME:,} characters")
    if len(want) > MAX_WANT:
        raise BadQuery(f"want must be at most {MAX_WANT} characters")
    if not words.asked(resume) and not wish.read(want):
        raise BadQuery("add your résumé, or say what kind of job you want")
    return resume, want


async def read_raw(request: Request) -> bytes | None:
    """The request's body, or None when it is longer than MAX_BODY."""
    raw = bytearray()
    async for part in request.stream():
        raw += part
        if len(raw) > MAX_BODY:
            return None
    return bytes(raw)


async def answer(request: Request, read_query: Callable[[], Query]):
    """The reply to one request (read_query checks its filters): one page of the jobs that fit, best first, as
    {jobs, reading, total_estimate}. Each job also has `copies` (the same posting in other places)."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        return replies.error(415, "not_json", "Send JSON.")
    raw = await read_raw(request)
    if raw is None:
        return replies.error(413, "too_long", "That résumé is too long. Send at most 12,000 characters.")
    return await run_in_threadpool(_answer, read_query, raw)


def _answer(read_query: Callable[[], Query], raw: bytes):
    """Check the request and work out the list."""
    query = read_query()
    resume, want = read_body(raw)
    try:
        return replies.plain(fitting(query, resume, want))
    except NotNow as e:
        return replies.error(503, e.code, e.message, {"Retry-After": str(e.retry)})


def fitting(query: Query, resume: str, want: str) -> dict:
    """The page of jobs that fit, once it is this request's turn; NotNow when it can't be soon."""
    if not keeper.ready:
        raise NotNow("starting", "Résumé matching is starting up. Try again in a minute.", 20)
    if not _waiting.acquire(blocking=False):
        raise NotNow("busy", "The site is busy. Try again in a moment.", 5)
    try:
        return _page(query, resume, want)
    finally:
        _waiting.release()


def _page(query: Query, resume: str, want: str) -> dict:
    """The page of jobs that `query` asks for, for this person."""
    with db.connect() as conn:
        raw, levels, reading = engine.matching_ids(conn, query, _LEVELS)
    allowed = _numbers(raw)
    suits = _SUITS[np.frombuffer(levels or b"", dtype=">i2").astype(np.int64)]
    key = _hash(resume, want, hashlib.sha256((raw or b"") + (levels or b"")).hexdigest())
    fits = _lists.get(key)
    if fits is None:
        with _turn:
            who = _hash(resume)  # without the wish, so that changing it doesn't mean reading the résumé again
            person = _people.get(who)
            if person is None:
                person = board.person(resume, keeper.model)
                _people.put(who, person)
            fits = keeper.board.match(board.wishing(person, want, keeper.model), allowed, suits)
        _lists.put(key, fits)
    here = fits[(query.page - 1) * query.limit : query.page * query.limit]
    with db.connect() as conn:
        rows = {j["id"]: j for j in engine.by_ids(conn, [f.job_id for f in here])}
    jobs = [{**rows[f.job_id], "copies": f.copies} for f in here if f.job_id in rows]
    return {"jobs": jobs, "next_cursor": None, "reading": asdict(reading), "total_estimate": len(fits)}
