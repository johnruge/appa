"""The match queue: write each public job's row for résumé matching (appa/match), then have the small language model
read its title and its posting. All of it happens once, when a job's text arrives or changes. The words take under a
millisecond; the model takes about a tenth of a second on the server, so it has a thread of its own and never holds up
the other queues.
"""

from __future__ import annotations

import hashlib

from psycopg import Connection
from psycopg_pool import ConnectionPool

from appa.match import board, words
from appa.match.model import TITLE_TOKENS, Model, reads

# What a row is made from.
_SOURCE = "md5(concat_ws(E'\\n', j.company, j.title, t.hash, p.version, p.hash))"
_DUE = f"""
    SELECT j.id, j.company, j.title, left(t.text, {words.MAX_BODY}) AS text, p.duties, p.asks, d.source
    FROM (
      SELECT j.id, {_SOURCE} AS source
      FROM jobs j LEFT JOIN job_text t ON t.job_id = j.id LEFT JOIN job_points p ON p.job_id = j.id
        LEFT JOIN job_match m ON m.job_id = j.id
      WHERE j.public AND j.closed_at IS NULL
        AND p.job_id IS NOT NULL  -- its points come first (pointing.py), so it's read once
        AND (m.job_id IS NULL OR m.version < %s OR m.source <> {_SOURCE})
      ORDER BY j.first_seen_at DESC LIMIT %s) d
    JOIN jobs j ON j.id = d.id LEFT JOIN job_text t ON t.job_id = j.id LEFT JOIN job_points p ON p.job_id = j.id
"""
# The jobs that are still there, kept from being deleted until their rows are in. One that a read is saving or deleting
# right now is left for the next pass: waiting for it here could end in a deadlock.
_STILL_THERE = "SELECT id FROM jobs WHERE id = ANY(%s) FOR KEY SHARE SKIP LOCKED"
# A job whose title, points and text give the model the same words as before keeps its numbers.
_SAVE = """
    INSERT INTO job_match (job_id, kin, terms, counts, reads, source, version, changed_at)
    VALUES (%s, %s, %s, %s, %s, %s, %s, clock_timestamp())
    ON CONFLICT (job_id) DO UPDATE
      SET kin = EXCLUDED.kin, terms = EXCLUDED.terms, counts = EXCLUDED.counts, source = EXCLUDED.source,
          version = EXCLUDED.version, changed_at = EXCLUDED.changed_at, reads = EXCLUDED.reads,
          vec = CASE WHEN job_match.reads = EXCLUDED.reads THEN job_match.vec END,
          title_vec = CASE WHEN job_match.kin = EXCLUDED.kin THEN job_match.title_vec END
"""
# Copies of a posting (one per city) read the same: they take the numbers of the one that was read.
_COPY = """
    UPDATE job_match m SET vec = d.vec, changed_at = clock_timestamp()
    FROM (SELECT DISTINCT ON (reads) reads, vec FROM job_match WHERE vec IS NOT NULL AND reads = ANY(%s)) d
    WHERE m.reads = d.reads AND m.vec IS NULL
"""
_UNREAD = f"""
    SELECT m.job_id, m.reads, j.title, p.duties, p.asks, left(t.text, {words.MAX_BODY}) AS text
    FROM (SELECT job_id, reads FROM job_match WHERE vec IS NULL ORDER BY job_id DESC LIMIT %s) m
    JOIN jobs j ON j.id = m.job_id LEFT JOIN job_text t ON t.job_id = j.id LEFT JOIN job_points p ON p.job_id = j.id
"""

_TITLES = """
    SELECT m.job_id, j.title
    FROM (SELECT job_id FROM job_match WHERE title_vec IS NULL ORDER BY job_id DESC LIMIT %s) m
    JOIN jobs j ON j.id = m.job_id
"""
_SAVE_TITLE = """
    UPDATE job_match m SET title_vec = %s, changed_at = clock_timestamp()
    FROM jobs j WHERE m.job_id = ANY(%s) AND j.id = m.job_id AND j.title = %s AND m.title_vec IS NULL
"""


def _points(row: dict) -> list[str]:
    """A posting's main points, duties first."""
    return [*(row["duties"] or ()), *(row["asks"] or ())]


def fill(conn: Connection, limit: int) -> int:
    """Write the rows of up to `limit` open public jobs that have none, or whose posting changed; returns how many it
    looked at. Another thread may delete some of them meanwhile: those get no row."""
    due = conn.execute(_DUE, (words.VERSION, limit)).fetchall()
    rows, told = [], []
    for r in due:
        row, text = board.job_row(r["id"], r["company"], r["title"], _points(r), r["text"] or "")
        digest = hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()
        rows.append((row.job_id, row.kin, row.terms, row.counts, digest, r["source"], words.VERSION))
        told.append(digest)
    if rows:
        with conn.cursor() as cur:
            there = {r["id"] for r in cur.execute(_STILL_THERE, ([r["id"] for r in due],))}
            cur.executemany(_SAVE, [row for row in rows if row[0] in there])
            cur.execute(_COPY, (told,))
    return len(rows)


def forget(conn: Connection) -> int:
    """Remove the rows of jobs that closed or are no longer shown, so that neither the table nor the website's memory
    grows for ever; returns how many. A job that opens again gets a new row."""
    return conn.execute(
        "DELETE FROM job_match m USING jobs j WHERE j.id = m.job_id AND (j.closed_at IS NOT NULL OR NOT j.public)"
    ).rowcount


def read_titles(pool: ConnectionPool, model: Model, limit: int) -> int:
    """Have the model read the titles of up to `limit` jobs it hasn't read, the newest first; returns how many. A title
    is a few words, and many jobs share one, so this takes a small part of the time the postings do."""
    with pool.connection() as conn:
        rows = conn.execute(_TITLES, (limit,)).fetchall()
    jobs: dict[str, list[int]] = {}
    for r in rows:
        jobs.setdefault(r["title"], []).append(r["job_id"])
    if jobs:
        vecs = model.jobs(list(jobs), TITLE_TOKENS)
        with pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(_SAVE_TITLE, [(v, ids, t) for (t, ids), v in zip(jobs.items(), vecs, strict=True)])
    return len(rows)


def read(pool: ConnectionPool, model: Model, limit: int) -> int:
    """Have the model read up to `limit` jobs it hasn't read, the newest first; returns how many it was asked for."""
    with pool.connection() as conn:
        rows = conn.execute(_UNREAD, (limit,)).fetchall()
    texts = {r["reads"]: reads(r["title"], _points(r), r["text"] or "") for r in rows}
    if texts:
        vecs = model.jobs(list(texts.values()))  # takes seconds, so no connection is held meanwhile
        with pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(
                "UPDATE job_match SET vec = %s, changed_at = clock_timestamp() WHERE reads = %s AND vec IS NULL",
                [(v, digest) for digest, v in zip(texts, vecs, strict=True)],
            )
    return len(rows)
