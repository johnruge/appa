"""The points queue: pick the main points of postings whose text is new, changed, or was read by older rules."""

from __future__ import annotations

from psycopg import Connection

from appa.tags import points

_DUE = """
    SELECT t.job_id, t.text, t.hash FROM job_text t JOIN (
      SELECT j.id FROM jobs j JOIN job_text t ON t.job_id = j.id LEFT JOIN job_points p ON p.job_id = j.id
      WHERE j.public AND j.closed_at IS NULL AND (p.job_id IS NULL OR p.version < %s OR p.hash <> t.hash)
      ORDER BY j.levels && ARRAY['new_grad', 'entry'] DESC, j.first_seen_at DESC LIMIT %s) due ON due.id = t.job_id
"""
_SAVE = """
    INSERT INTO job_points (job_id, duties, asks, more, hash, version) VALUES (%s, %s, %s, %s, %s, %s)
    ON CONFLICT (job_id) DO UPDATE
      SET duties = EXCLUDED.duties, asks = EXCLUDED.asks, more = EXCLUDED.more, hash = EXCLUDED.hash,
          version = EXCLUDED.version
"""


def fill(conn: Connection, limit: int) -> int:
    """Pick the points of up to `limit` open public jobs that need it, new-grad and entry jobs first; returns how many.
    A posting with no clear sections is saved with none, so it isn't picked again."""
    rows = conn.execute(_DUE, (points.VERSION, limit)).fetchall()
    found = [(r["job_id"], points.points(r["text"]), r["hash"]) for r in rows]
    with conn.cursor() as cur:
        cur.executemany(_SAVE, [(i, list(p.duties), list(p.asks), p.more, h, points.VERSION) for i, p, h in found])
    return len(rows)
