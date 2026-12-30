"""`appa reset-jobs`: empty the board for a fresh start, keeping every source.

Deletes every job and what hangs off it (sightings, posting text, evidence), the title-word list and the
read history, then sets each source back to "never read": its next read is a backfill, so jobs already up
take the board's own posted date instead of all showing as new today. Sources set aside stay set aside
(and keep being re-probed weekly), and per-host pacing (fetch_limits) is kept. Runs as appa_owner
(MIGRATE_DATABASE_URL), in one transaction. Stop the poller first.
"""

from __future__ import annotations

from appa.store import db

WIPE = """
    TRUNCATE passed_over, job_pages, job_evidence, job_points, job_match, job_text, job_sightings, jobs, title_words,
      poll_runs RESTART IDENTITY
"""
# A source set aside keeps its failure count: the poller re-probes a set-aside source weekly only while its
# failures are at the limit (Poller.pick), so zeroing them would leave it switched off for good.
FORGET = """
    UPDATE sources SET backfilled = false, last_ok_at = NULL, last_count = NULL, low_reads = 0,
      failures = CASE WHEN enabled THEN 0 ELSE failures END,
      last_error = CASE WHEN enabled THEN NULL ELSE last_error END,
      next_poll_at = now()
"""


def run(env: str = "MIGRATE_DATABASE_URL") -> tuple[int, int]:
    """Empty the job tables and reset the sources; returns (jobs deleted, sources kept)."""
    with db.direct(env) as conn:
        with conn.transaction():
            jobs = conn.execute("SELECT count(*) AS n FROM jobs").fetchone()["n"]
            conn.execute(WIPE)
            kept = conn.execute(FORGET).rowcount
    return jobs, kept
