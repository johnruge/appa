"""The tables and who may touch them."""

import psycopg
import pytest

from appa.store import migrate


def test_migrations_are_named_in_order():
    names = [p.name for p in migrate.files()]
    assert names == sorted(names) and names[0] == "0001_init.sql"


def test_migrating_again_does_nothing(pg, monkeypatch):
    monkeypatch.setenv("_APPA_TEST_OWNER", pg.owner)
    assert migrate.run("_APPA_TEST_OWNER") == []


def test_poller_writes_jobs(pg):
    with pg.connect("poller") as c:
        c.execute(
            "INSERT INTO jobs (key, company, company_norm, title, title_norm, url) VALUES (%s,%s,%s,%s,%s,%s)",
            ("gh:1", "Acme", "acme", "Software Engineer I", "software engineer i", "https://x.example/1"),
        )
        row = c.execute("SELECT title_tsv::text AS t FROM jobs").fetchone()
    assert "'i'" in row["t"]  # "Engineer I" keeps its I: no stopwords in title_cfg


def test_web_can_read_jobs_but_not_write_them(pg):
    with pg.connect("web") as c:
        c.execute("SELECT count(*) FROM jobs")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(
                "INSERT INTO jobs (key, company, company_norm, title, title_norm, url) VALUES ('k','a','a','t','t','u')"
            )


def test_web_never_reads_posting_text(pg):
    with pg.connect("web") as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("SELECT text FROM job_text")


def test_app_roles_are_not_superusers(pg):
    for role in ("poller", "web", "owner"):
        with pg.connect(role) as c:
            assert not c.execute("SELECT rolsuper FROM pg_roles WHERE rolname = current_user").fetchone()["rolsuper"]
