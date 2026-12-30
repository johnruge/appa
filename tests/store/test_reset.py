"""`appa reset-jobs`: every job goes, every source stays and is read afresh."""

from psycopg import sql

from appa import cli
from appa.store import reset


def _fill(pg) -> int:
    """One source that has been read, with a job, its sighting, text, evidence and a run; returns the source id."""
    with pg.connect("poller") as c:
        sid = c.execute(
            "INSERT INTO sources (kind, name, slug, complete, enabled, backfilled, last_ok_at, last_count, failures, "
            "last_error, next_poll_at) VALUES ('board', 'greenhouse', 'acme', true, true, true, now(), 40, 2, "
            "'http_500', now() + interval '6 hours') RETURNING id"
        ).fetchone()["id"]
        jid = c.execute(
            "INSERT INTO jobs (key, company, company_norm, title, title_norm, url) "
            "VALUES ('gh:1', 'Acme', 'acme', 'Engineer', 'engineer', 'https://x.example/1') RETURNING id"
        ).fetchone()["id"]
        c.execute(
            "INSERT INTO job_sightings (job_id, source_id, url) VALUES (%s, %s, 'https://x.example/1')", (jid, sid)
        )
        c.execute("INSERT INTO job_text (job_id, text, hash) VALUES (%s, 'text', 'h')", (jid,))
        c.execute("INSERT INTO job_evidence (job_id, tag, value, rule) VALUES (%s, 'level', 'entry', 'r')", (jid,))
        c.execute("INSERT INTO poll_runs (source_id, started_at, ok) VALUES (%s, now(), true)", (sid,))
        c.execute("INSERT INTO title_words (word, ndoc) VALUES ('engineer', 1)")
        c.execute("INSERT INTO fetch_limits (host) VALUES ('boards.greenhouse.io')")
        c.commit()
    return sid


def test_reset_deletes_every_job_and_reads_every_source_afresh(pg, monkeypatch):
    sid = _fill(pg)
    monkeypatch.setenv("_APPA_TEST_OWNER", pg.owner)
    with pg.connect("poller") as c:  # a board the poller set aside after 10 failures in a row
        aside = c.execute(
            "INSERT INTO sources (kind, name, slug, complete, enabled, failures, last_error) "
            "VALUES ('board', 'lever', 'gone', true, false, 10, 'http_404') RETURNING id"
        ).fetchone()["id"]
        c.commit()
    assert reset.run("_APPA_TEST_OWNER") == (1, 2)
    with pg.connect("poller") as c:
        for table in ("jobs", "job_sightings", "job_text", "job_evidence", "poll_runs", "title_words"):
            assert (
                c.execute(sql.SQL("SELECT count(*) AS n FROM {}").format(sql.Identifier(table))).fetchone()["n"] == 0
            ), table
        src = c.execute("SELECT * FROM sources WHERE id = %s", (sid,)).fetchone()
        assert src["backfilled"] is False  # the next read is a backfill: old jobs keep their own dates
        assert (src["last_ok_at"], src["last_count"], src["failures"], src["last_error"]) == (None, None, 0, None)
        gone = c.execute("SELECT * FROM sources WHERE id = %s", (aside,)).fetchone()
        assert gone["enabled"] is False and gone["failures"] == 10  # still set aside, still re-probed weekly
        assert gone["backfilled"] is False
        assert c.execute("SELECT count(*) AS n FROM fetch_limits").fetchone()["n"] == 1  # pacing is kept
        new = c.execute(
            "INSERT INTO jobs (key, company, company_norm, title, title_norm, url) "
            "VALUES ('gh:2', 'Acme', 'acme', 'Engineer', 'engineer', 'https://x.example/2') RETURNING id"
        ).fetchone()["id"]
        assert new == 1  # ids start again


def test_reset_jobs_asks_for_yes(capsys):
    assert cli.main(["reset-jobs"]) == 2
    assert "--yes" in capsys.readouterr().out
