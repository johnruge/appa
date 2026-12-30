"""Posting text and tags. The text is stored privately in job_text (visible text only: anything a page hides
is dropped, since hidden text can carry instructions meant for bots). Tags come from appa.tags.tag() and go
into the jobs columns, with each rule's quote in job_evidence. Posting text is untrusted data: it is only
ever passed to the rules, never followed.
"""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Callable
from datetime import datetime

from psycopg import Connection, sql
from psycopg.types.json import Jsonb

from appa import tags as tagger
from appa.feeds import Detail
from appa.sources.text import html_to_text

log = logging.getLogger(__name__)

MAX_TEXT = 200_000
MAX_SNIPPET = 300
_HTML = re.compile(r"<\s*/?\s*[a-zA-Z][^>]*>|&lt;\s*/?\s*[a-zA-Z]")
COUNT_ONLY = re.compile(r"^\s*(\d+\+?|multiple|various|several) locations?\s*$", re.I)  # "2 Locations" names no place
_HIDDEN_LINE = re.compile(r"^\[HIDDEN-ON-PAGE\].*$", re.M)

# The Tags fields stored as columns on jobs, in order.
COLUMNS = (
    "level", "levels", "years_min", "years_max", "sponsorship", "citizenship", "clearance", "workplace", "country",
    "region", "places", "job_type", "family", "salary_min", "salary_max", "salary_currency", "deadline", "start_date",
    "start_immediately",
)  # fmt: skip


def visible_text(description: str | None) -> str:
    """The posting text a reader would see: HTML turned into text, hidden parts dropped, size capped."""
    raw = re.sub("[\x00\ud800-\udfff]", "", description or "")  # characters Postgres refuses
    if _HTML.search(raw):
        raw, _hidden = html_to_text(raw)
    raw = _HIDDEN_LINE.sub("", raw)
    return re.sub(r"\n{3,}", "\n\n", raw).strip()[:MAX_TEXT]


def save_text(conn: Connection, job_id: int, text: str, now: datetime) -> bool:
    """Store the job's text; returns True when it is new or different from what was stored."""
    if not text:
        return False
    digest = hashlib.sha256(text.encode()).hexdigest()
    row = conn.execute(
        """
        INSERT INTO job_text (job_id, text, hash, fetched_at) VALUES (%s, %s, %s, %s)
        ON CONFLICT (job_id) DO UPDATE SET text = EXCLUDED.text, hash = EXCLUDED.hash, fetched_at = EXCLUDED.fetched_at
          WHERE job_text.hash <> EXCLUDED.hash
        RETURNING job_id
        """,
        (job_id, text, digest, now),
    ).fetchone()
    return row is not None


def hints(conn: Connection, job_id: int) -> dict[str, str]:
    """The labels stated for a job, merged: the posting's own page wins, then boards (the employer's ATS), then
    lists."""
    rows = conn.execute(
        """
        SELECT js.hints FROM job_sightings js JOIN sources s ON s.id = js.source_id
        WHERE js.job_id = %s ORDER BY (s.kind = 'board'), js.last_seen_at
        """,
        (job_id,),
    ).fetchall()
    merged: dict[str, str] = {}
    for r in rows:
        merged.update({str(k): str(v) for k, v in (r["hints"] or {}).items()})
    page = conn.execute("SELECT hints FROM job_pages WHERE job_id = %s", (job_id,)).fetchone()
    if page:
        merged.update({str(k): str(v) for k, v in page["hints"].items() if v})
    merged.pop("links", None)
    return merged


def _snippet(s: str) -> str:
    """A quote cut to about 25 words."""
    return " ".join((s or "").split()[:25])[:MAX_SNIPPET]


def tag_job(conn: Connection, job_id: int) -> None:
    """Read the job's tags from its title, hints and text (if any) and store them with their evidence."""
    job = conn.execute("SELECT title, company, location FROM jobs WHERE id = %s", (job_id,)).fetchone()
    if not job:
        return
    text_row = conn.execute("SELECT text FROM job_text WHERE job_id = %s", (job_id,)).fetchone()
    text = text_row["text"] if text_row else ""
    posting = tagger.Posting(
        title=job["title"], company=job["company"], location=job["location"], text=text, hints=hints(conn, job_id)
    )
    tags = tagger.tag(posting)
    values = [list(v) if isinstance(v := getattr(tags, c), tuple) else v for c in COLUMNS]
    conn.execute(
        sql.SQL("UPDATE jobs SET {}, tags_version = %s, has_text = %s, updated_at = now() WHERE id = %s").format(
            sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in COLUMNS)
        ),
        (*values, tagger.VERSION, bool(text), job_id),
    )
    conn.execute("DELETE FROM job_evidence WHERE job_id = %s", (job_id,))
    seen = set()
    for ev in tags.evidence:
        if (ev.tag, ev.rule) in seen:
            continue
        seen.add((ev.tag, ev.rule))
        conn.execute(
            "INSERT INTO job_evidence (job_id, tag, value, rule, snippet) VALUES (%s, %s, %s, %s, %s)",
            (job_id, str(ev.tag)[:60], str(ev.value)[:200], str(ev.rule)[:120], _snippet(ev.snippet)),
        )


def tag_safely(conn: Connection, job_id: int) -> bool:
    """tag_job inside a savepoint: a rule that crashes or returns a bad value leaves the job's tags as they were."""
    try:
        with conn.transaction():
            tag_job(conn, job_id)
        return True
    except Exception as e:  # a broken rule must not lose the read that found the job
        log.warning("tagging job %s failed: %s", job_id, type(e).__name__)
        return False


def save_page(conn: Connection, job_id: int, detail: Detail, now: datetime) -> None:
    """Store what the job's own page says beside its text. When the source's list only counts the job's places ("3
    Locations"), the page's list of them becomes the job's location."""
    conn.execute(
        """
        INSERT INTO job_pages (job_id, hints, location, read_at) VALUES (%s, %s, %s, %s)
        ON CONFLICT (job_id) DO UPDATE
          SET hints = EXCLUDED.hints, location = EXCLUDED.location, read_at = EXCLUDED.read_at
        """,
        (job_id, Jsonb(detail.hints or {}), (detail.location or "")[:500], now),
    )
    if detail.location:
        conn.execute(
            "UPDATE jobs SET location = %s WHERE id = %s AND location ~* %s",
            (detail.location[:500], job_id, COUNT_ONLY.pattern),
        )


def retag(conn: Connection, limit: int, after: Callable[[int], object] = lambda job_id: None) -> int:
    """Re-tag up to `limit` jobs whose tags came from older rules (open jobs first), calling `after` on each;
    returns how many."""
    rows = conn.execute(
        """
        SELECT id FROM jobs WHERE tags_version < %s
        ORDER BY (closed_at IS NULL) DESC, (country IS DISTINCT FROM 'US') DESC, public DESC, id DESC
        LIMIT %s FOR UPDATE SKIP LOCKED
        """,
        (tagger.VERSION, limit),
    ).fetchall()
    done = 0
    for r in rows:
        if tag_safely(conn, r["id"]):
            done += 1
            try:
                with conn.transaction():
                    after(r["id"])
            except Exception as e:  # one odd job must not undo the batch
                log.warning("after tagging job %s: %s", r["id"], type(e).__name__)
        else:  # don't pick the same broken job again until the rules change
            conn.execute("UPDATE jobs SET tags_version = %s WHERE id = %s", (tagger.VERSION, r["id"]))
    return done
