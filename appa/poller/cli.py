"""`appa seed` and `appa poll`. Wire them into appa/cli.py with `register(subparsers)`; each subcommand's
`func` takes the parsed args and returns an exit code.

Both connect as appa_poller through POLLER_DATABASE_URL (or DATABASE_URL when that's unset). `appa poll`
also needs CRAWLER_CONTACT: a contact page or project address for the User-Agent, never a personal email.
"""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from appa.poller import sources
from appa.poller.config import Settings
from appa.store import db

log = logging.getLogger(__name__)


def dsn() -> str:
    """The poller's connection string: POLLER_DATABASE_URL, else DATABASE_URL."""
    return os.environ.get("POLLER_DATABASE_URL", "").strip() or db.url("DATABASE_URL")


def seed(args: argparse.Namespace) -> int:
    """Add boards (from a sqlite file and the committed seed CSVs) and every list feed to the sources table."""
    try:
        url = dsn()
    except db.NoDatabase as e:
        print(str(e))
        return 2
    settings = Settings()
    boards = []
    if getattr(args, "sqlite", None):
        path = Path(args.sqlite)
        if not path.is_file():
            print(f"no such file: {path}")
            return 2
        boards += sources.boards_from_sqlite(path)
    seeds = sources.boards_from_csv(Path(args.seeds) if getattr(args, "seeds", None) else sources.SEEDS_DIR)
    with psycopg.connect(url, row_factory=dict_row, connect_timeout=5, application_name="appa-seed") as conn:
        conn.execute("SET statement_timeout = '60s'")
        added_boards = sources.add_boards(conn, boards, settings) + sources.add_boards(
            conn, seeds, settings, names=True
        )
        added_lists = 0 if getattr(args, "no_lists", False) else sources.add_lists(conn, settings)
        sources.sync_public_use(conn)
    print(f"boards: {len(boards) + len(seeds)} read, {added_boards} new; lists: {added_lists} new")
    return 0


def poll(args: argparse.Namespace) -> int:
    """Run the poll loop (or one pass with --once) and print each pass's totals."""
    from appa.poller.run import Poller, set_user_agent

    try:
        set_user_agent(os.environ.get("CRAWLER_CONTACT"))
        url = dsn()
    except (ValueError, db.NoDatabase) as e:
        print(str(e))
        return 2
    settings = Settings()
    if getattr(args, "workers", None):
        settings.workers = max(1, min(int(args.workers), 32))
    with Poller(url, settings) as poller:
        results = poller.loop(once=args.once, limit=args.limit, kind=args.kind)
    ok = [r for r in results if r.get("ok")]
    failed = [r for r in results if not r.get("ok")]
    print(
        f"reads: {len(ok)} ok, {len(failed)} failed; seen {sum(r['seen'] for r in ok)}, "
        f"new {sum(r['new'] for r in ok)}, closed {sum(r['closed'] for r in ok)}, "
        f"boards discovered {sum(r.get('discovered', 0) for r in ok)}"
    )
    for r in failed:
        print(f"  source {r['source']}: {r['error']}")
    return 0


def _positive(value: str) -> int:
    """An argparse type: a whole number of at least 1."""
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def register(subparsers) -> None:
    """Add the `seed` and `poll` subcommands to an argparse subparsers object."""
    p = subparsers.add_parser("seed", help="add boards and list feeds to the sources table")
    p.add_argument("sqlite", nargs="?", help="an old appa sqlite file to import boards from (read-only)")
    p.add_argument("--seeds", help="a folder of seed CSVs (ats,slug,company); default appa/feeds/seeds")
    p.add_argument("--no-lists", action="store_true", help="don't add the list feeds")
    p.set_defaults(func=seed)

    p = subparsers.add_parser("poll", help="read sources and save jobs, until stopped")
    p.add_argument("--once", action="store_true", help="read what's due once, then stop")
    p.add_argument("--limit", type=_positive, help="read at most this many sources per pass")
    p.add_argument("--kind", choices=("board", "list"), help="read only boards or only lists")
    p.add_argument("--workers", type=_positive, help="parallel reads (default 8, POLL_WORKERS)")
    p.set_defaults(func=poll)
