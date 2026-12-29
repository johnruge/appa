"""`appa seed`: boards from an old sqlite file and the seed CSVs, plus every list feed."""

import dataclasses
import sqlite3
import types

from appa import feeds
from appa.poller import cli, sources


def _sqlite(path, rows):
    """An old-style appa sqlite file with a boards table (more columns than the seed reads)."""
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE boards (id INTEGER PRIMARY KEY, ats TEXT NOT NULL, slug TEXT NOT NULL, company TEXT NOT NULL "
            "DEFAULT '', found_via TEXT, enabled INTEGER, last_error TEXT, created_at TEXT, UNIQUE (ats, slug))"
        )
        db.executemany(
            "INSERT INTO boards (ats, slug, company, found_via, last_error, created_at) VALUES (?, ?, ?, 'x', 'boom', 'now')",
            rows,
        )


def _args(path=None, seeds=None, no_lists=False):
    """Parsed `appa seed` arguments."""
    return types.SimpleNamespace(
        sqlite=str(path) if path else None, seeds=str(seeds) if seeds else None, no_lists=no_lists
    )


def _sources(pg):
    """Every source row."""
    with pg.connect() as c:
        return c.execute(
            "SELECT kind, name, slug, company, public_use, complete, poll_every FROM sources ORDER BY id"
        ).fetchall()


def test_seed_imports_boards_from_sqlite_read_only(pg, tmp_path, monkeypatch):
    monkeypatch.setenv("POLLER_DATABASE_URL", pg.poller)
    db = tmp_path / "appa.sqlite"
    _sqlite(
        db,
        [
            ("greenhouse", "Figma", "Figma"),
            ("ashby", "ramp", "Ramp"),
            ("ashby", "Ramp", "Ramp"),  # same board, other case
            ("workday", "NVIDIA:WD5:NVIDIAExternalCareerSite", "NVIDIA"),
            ("nosuchats", "x", "X"),  # not a registered feed: skipped
            ("lever", "bad\nslug", "Bad"),
        ],
    )
    before = db.read_bytes()
    empty = tmp_path / "no-seeds"
    assert cli.seed(_args(db, empty, no_lists=True)) == 0
    rows = _sources(pg)
    assert [(r["name"], r["slug"]) for r in rows] == [
        ("greenhouse", "figma"),
        ("ashby", "ramp"),
        ("workday", "nvidia:wd5:NVIDIAExternalCareerSite"),
    ]
    assert all(r["kind"] == "board" and r["complete"] for r in rows)
    assert {r["public_use"] for r in rows} <= set(feeds.PUBLIC_USE)
    assert rows[0]["public_use"] == feeds.boards_registry()["greenhouse"].public_use
    assert db.read_bytes() == before  # opened read-only
    assert cli.seed(_args(db, empty, no_lists=True)) == 0  # again: nothing new
    assert len(_sources(pg)) == 3


def test_seed_reads_seed_csvs_and_adds_every_list(pg, tmp_path, monkeypatch):
    monkeypatch.setenv("POLLER_DATABASE_URL", pg.poller)
    seeds = tmp_path / "seeds"
    seeds.mkdir()
    (seeds / "a.csv").write_text("ats,slug,company\nlever,palantir,Palantir\ngreenhouse,figma,Figma\n")
    (seeds / "notes.txt").write_text("ignored")
    assert cli.seed(_args(seeds=seeds)) == 0
    rows = _sources(pg)
    boards = [(r["name"], r["slug"]) for r in rows if r["kind"] == "board"]
    lists = {r["name"]: r for r in rows if r["kind"] == "list"}
    assert boards == [("lever", "palantir"), ("greenhouse", "figma")]
    assert set(lists) == set(feeds.lists_registry())
    assert all(not r["complete"] and r["slug"] == "" for r in lists.values())
    for name, r in lists.items():
        assert r["public_use"] == feeds.lists_registry()[name].public_use


def test_seed_without_a_database_says_so(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv("POLLER_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert cli.seed(_args(seeds=tmp_path)) == 2
    assert "DATABASE_URL" in capsys.readouterr().out


def test_public_use_follows_the_feed(pg, monkeypatch):
    with pg.connect() as c:
        c.execute(
            "INSERT INTO sources (kind, name, public_use, complete) VALUES ('board', 'greenhouse', 'allowed', true)"
        )
        gh = feeds.boards_registry()["greenhouse"]
        monkeypatch.setitem(feeds.BOARDS, "greenhouse", dataclasses.replace(gh, public_use="forbidden"))
        changed = sources.sync_public_use(c)
        assert len(changed) == 1
        assert c.execute("SELECT public_use FROM sources").fetchone()["public_use"] == "forbidden"


def test_register_adds_the_two_commands():
    import argparse

    parser = argparse.ArgumentParser()
    cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(["seed", "data/appa.sqlite", "--no-lists"])
    assert args.func is cli.seed and args.sqlite == "data/appa.sqlite" and args.no_lists
    args = parser.parse_args(["poll", "--once", "--limit", "5", "--kind", "board"])
    assert args.func is cli.poll and args.once and args.limit == 5 and args.kind == "board"
