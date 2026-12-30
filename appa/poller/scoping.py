"""Keeping only the jobs appa is for (appa/tags/scope.py): U.S. jobs for people starting out.

A listing outside that is never saved: `passed_over` remembers its key and what the listing looked like, so the
next read skips it without tagging it or opening its page. A saved job whose text or page later shows it is out
is deleted and remembered the same way. When a job's country isn't clear and its board gives the country on the
posting's own page, that page is asked first, and the job stays hidden until it answers or appa gives up on it: 'ask'
if the job looks like the U.S. so far, 'hold' if it doesn't.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from psycopg import Connection

from appa import feeds
from appa import tags as tagger
from appa.feeds import Listing
from appa.poller import tagging
from appa.tags import scope

log = logging.getLogger(__name__)

SEEN_EVERY = timedelta(days=7)  # how often a passed-over posting's seen_at moves forward
FORGET_AFTER = timedelta(days=30)  # a passed-over posting no read has listed for this long is forgotten
TEXT_READ = 20_000  # letters of the posting the place rules read


@dataclass(frozen=True)
class Passed:
    """A posting left out before, that this read should judge again."""

    first_seen_at: datetime


def digest(x: Listing) -> str:
    """A short fingerprint of everything the listing says that the rules read."""
    said = json.dumps([x.title, x.location, x.hints, x.description or ""], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(said.encode()).hexdigest()[:32]


def can_ask(boards: list[str]) -> bool:
    """Whether any of these boards gives a job's country on the posting's own page."""
    registry = feeds.boards_registry()
    return any(b in registry and registry[b].detail for b in boards)


def verdict(tags: tagger.Tags, place: scope.Where, page_left: bool) -> str:
    """What to do with a job: 'ok', 'ask' or 'hold' to keep it (see the module), or why it's left out: 'level',
    'abroad' or 'unknown'. `page_left` says whether its own page could still tell us its country."""
    if not scope.level_fits(tags):
        return "level"
    if page_left and not place.sure:
        return "ask" if place.side == "us" else "hold"
    return "ok" if place.side in ("us", "remote") else place.side


KEEP = ("ok", "ask", "hold")


def _where(location: str, country: str, title: str, text: str, board: scope.Board) -> scope.Where:
    """scope.where(), or "remote" (kept) if a rule breaks on an odd posting: a broken rule must not lose a job."""
    try:
        return scope.where(location, country, title, text[:TEXT_READ], board)
    except Exception as e:
        log.warning("place rules failed: %s", type(e).__name__)
        return scope.Where("remote", "")


# ---- before a listing is saved ------------------------------------------------------------------------------


def count_board(conn: Connection, source: dict, listings: list[Listing]) -> None:
    """Store how many of a board's jobs are in the U.S. and abroad: it decides the ones that don't say."""
    if source["kind"] != "board":
        return
    sides = [scope.side_of(x.location, (x.hints or {}).get("country", "")) for x in listings]
    conn.execute(
        "UPDATE sources SET us_jobs = %s, abroad_jobs = %s WHERE id = %s",
        (sides.count("us"), sides.count("abroad"), source["id"]),
    )


def known(conn: Connection, source: dict, listings: list[Listing], now: datetime) -> tuple[set[str], dict[str, Passed]]:
    """The keys of this read's listings to skip because they were left out before, and the ones left out before
    that must be judged again: the listing or the rules changed, or a board now lists what only a list had."""
    rows = conn.execute(
        """
        SELECT p.key, p.source_id, p.digest, p.rules, p.why, p.first_seen_at, p.seen_at, s.kind
        FROM passed_over p JOIN sources s ON s.id = p.source_id WHERE p.key = ANY(%s)
        """,
        ([x.key for x in listings],),
    ).fetchall()
    was = {r["key"]: r for r in rows}
    skip, again, first_digests, seen = set(), {}, [], []
    for x in listings:
        r = was.get(x.key)
        if not r:
            continue
        if r["source_id"] == source["id"]:
            fresh = digest(x)
            # No digest: a saved job was dropped before its board was read with today's rules. Its level was known, but
            # its place is judged once more, with all the listing now says.
            changed = r["digest"] != fresh and (r["digest"] != "" or r["why"] != "level")
            if not r["digest"] and not changed:
                first_digests.append((fresh, x.key))
        else:  # another source's word counts only when it's the employer's own board against a list
            changed = source["kind"] == "board" and r["kind"] != "board"
        if changed or r["rules"] != scope.VERSION:
            again[x.key] = Passed(r["first_seen_at"])
            continue
        skip.add(x.key)
        if r["seen_at"] <= now - SEEN_EVERY:
            seen.append(x.key)
    if first_digests:
        with conn.cursor() as cur:
            cur.executemany("UPDATE passed_over SET digest = %s WHERE key = %s", first_digests)
    if seen:
        conn.execute("UPDATE passed_over SET seen_at = %s WHERE key = ANY(%s)", (now, seen))
    return skip, again


def fits(conn: Connection, source: dict, x: Listing, now: datetime) -> bool:
    """Whether a listing appa doesn't have yet should be saved; one that shouldn't is remembered."""
    text = tagging.visible_text(x.description)
    hints = {str(k): str(v) for k, v in (x.hints or {}).items() if k != "links"}
    try:
        tags = tagger.tag(tagger.Posting(x.title, x.company, x.location, text, hints))
    except Exception as e:  # save_job() tags it again, and notes the failure
        log.warning("tagging a new listing failed: %s", type(e).__name__)
        return True
    board = scope.NO_BOARD
    if source["kind"] == "board":
        row = conn.execute("SELECT us_jobs, abroad_jobs FROM sources WHERE id = %s", (source["id"],)).fetchone()
        board = scope.Board(row["us_jobs"], row["abroad_jobs"])
    place = _where(x.location, hints.get("country", ""), x.title, text, board)
    # A list's word is checked against the employer's own board later, so only a board's page is worth waiting for.
    out = verdict(tags, place, source["kind"] == "board" and can_ask([source["name"]]))
    if out in KEEP:
        return True
    _remember(conn, x.key, source["id"], digest(x), out, now, now)
    return False


def _remember(conn: Connection, key: str, source_id: int, dig: str, why: str, first: datetime, now: datetime) -> None:
    """Note a posting as left out."""
    conn.execute(
        """
        INSERT INTO passed_over (key, source_id, digest, rules, why, first_seen_at, seen_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (key) DO UPDATE SET source_id = EXCLUDED.source_id, digest = EXCLUDED.digest,
          rules = EXCLUDED.rules, why = EXCLUDED.why, seen_at = EXCLUDED.seen_at
        """,
        (key, source_id, dig, scope.VERSION, why, first, now),
    )


# ---- after a job is saved or tagged --------------------------------------------------------------------------


def settle(conn: Connection, job_id: int, now: datetime, tries: int) -> bool:
    """Decide again whether a saved job belongs, after its tags or page changed. Deletes it when it doesn't, and
    returns whether it was kept. `tries` is how often a page is asked before appa decides without it."""
    job = conn.execute(
        """
        SELECT j.key, j.title, j.location, j.levels, j.first_seen_at, j.country_check, j.describe_tries,
               left(t.text, %s) AS text, p.job_id IS NOT NULL AS page_read, p.location AS page_location
        FROM jobs j LEFT JOIN job_text t ON t.job_id = j.id LEFT JOIN job_pages p ON p.job_id = j.id WHERE j.id = %s
        """,
        (TEXT_READ, job_id),
    ).fetchone()
    if not job:
        return False
    seen = conn.execute(
        """
        SELECT js.source_id, js.digest, js.hints->>'country' AS country, s.kind, s.name, s.us_jobs, s.abroad_jobs
        FROM job_sightings js JOIN sources s ON s.id = js.source_id
        WHERE js.job_id = %s ORDER BY s.kind = 'board' DESC, js.last_seen_at DESC, js.source_id
        """,
        (job_id,),
    ).fetchall()
    if not seen or not job["levels"]:  # nobody lists it, or it could never be tagged: leave it be
        return True
    boards = [r for r in seen if r["kind"] == "board"]
    mix = scope.Board(sum(r["us_jobs"] for r in boards), sum(r["abroad_jobs"] for r in boards))
    # A page may name only the first place's country: what the board's list said counts too.
    countries = [tagging.hints(conn, job_id).get("country"), *(r["country"] for r in boards)]
    place = _where(
        "; ".join(x for x in (job["page_location"], job["location"]) if x),
        ", ".join(x for x in countries if x), job["title"], job["text"] or "", mix,
    )  # fmt: skip
    page_left = not job["page_read"] and job["describe_tries"] < tries and can_ask([r["name"] for r in boards])
    out = verdict(tagger.Tags(levels=tuple(job["levels"])), place, page_left)
    if out in KEEP:
        if out != job["country_check"]:
            conn.execute("UPDATE jobs SET country_check = %s WHERE id = %s", (out, job_id))
        return True
    first = min(job["first_seen_at"], now)
    _remember(conn, job["key"], seen[0]["source_id"], seen[0]["digest"], out, first, now)
    conn.execute("DELETE FROM jobs WHERE id = %s", (job_id,))
    return False


def drop_senior(conn: Connection, limit: int, now: datetime) -> int:
    """Delete up to `limit` jobs saved before appa kept only starters' levels, by the level they already have (so
    they needn't be read again); returns how many. Finds nothing once every job has today's tags."""
    rows = conn.execute(
        """
        SELECT j.id, j.key, j.first_seen_at, s.source_id, s.digest
        FROM jobs j JOIN LATERAL (
          SELECT js.source_id, js.digest FROM job_sightings js JOIN sources o ON o.id = js.source_id
          WHERE js.job_id = j.id ORDER BY o.kind = 'board' DESC, js.last_seen_at DESC, js.source_id LIMIT 1) s ON true
        WHERE j.tags_version < %s AND cardinality(j.levels) > 0 AND NOT j.levels && %s::text[]
        LIMIT %s FOR UPDATE OF j SKIP LOCKED
        """,
        (tagger.VERSION, list(scope.LEVELS), limit),
    ).fetchall()
    for r in rows:
        _remember(conn, r["key"], r["source_id"], r["digest"], "level", min(r["first_seen_at"], now), now)
    if rows:
        conn.execute("DELETE FROM jobs WHERE id = ANY(%s)", ([r["id"] for r in rows],))
    return len(rows)


def forget(conn: Connection, now: datetime) -> int:
    """Forget passed-over postings no read has listed for a month; returns how many."""
    return conn.execute("DELETE FROM passed_over WHERE seen_at < %s", (now - FORGET_AFTER,)).rowcount
