"""The sources table: one row per company board (kind 'board': ats, slug, company) and per list feed (kind
'list'). Rows come from `appa seed` (a sqlite file of known boards, the committed seed CSVs, every list
feed) and from discovery (a board link seen in any list's rows). `public_use` always follows the feed's
own declaration in appa/feeds.
"""

from __future__ import annotations

import csv
import logging
import re
import sqlite3
from pathlib import Path

from psycopg import Connection

from appa import feeds
from appa.poller.config import Settings

log = logging.getLogger(__name__)

SEEDS_DIR = Path(feeds.__file__).resolve().parent / "seeds"
_ATS = re.compile(r"^[a-z0-9_]{1,40}$")
MAX_SLUG = 300
MAX_COMPANY = 300
CASELESS = ("greenhouse", "greenhouse_eu", "lever", "lever_eu", "ashby")  # ATSs whose slugs ignore case


def clean_board(ats: str, slug: str, company: str = "") -> tuple[str, str, str] | None:
    """A board row made safe to store: a known ATS, a short one-line slug and company; None if it isn't one."""
    ats = (ats or "").strip().lower()
    slug = (slug or "").strip()
    company = " ".join((company or "").split())[:MAX_COMPANY]
    if not _ATS.match(ats) or ats not in feeds.boards_registry() or not slug or len(slug) > MAX_SLUG:
        return None
    if any(c.isspace() or ord(c) < 32 for c in slug):  # slugs are one word; anything else is junk
        return None
    if ats in CASELESS:
        slug = slug.lower()
    elif ats == "workday" and slug.count(":") == 2:  # tenant:wdN:site; only the site name keeps its case
        tenant, wd, site = slug.split(":")
        slug = f"{tenant.lower()}:{wd.lower()}:{site}"
    return ats, slug, company


def add_boards(conn: Connection, rows, settings: Settings, names: bool = False) -> int:
    """Insert boards that aren't there yet; returns how many were new. With `names`, boards that are there take the
    company names given here (the seed file's are checked by hand)."""
    added = 0
    for row in rows:
        board = clean_board(*row)
        if not board:
            continue
        ats, slug, company = board
        feed = feeds.boards_registry()[ats]
        cur = conn.execute(
            """
            INSERT INTO sources (kind, name, slug, company, public_use, complete, poll_every)
            VALUES ('board', %s, %s, %s, %s, true, %s)
            ON CONFLICT (kind, name, slug) DO NOTHING
            """,
            (ats, slug, company, _use(feed.public_use), settings.board_every),
        )
        added += cur.rowcount
        if names and not cur.rowcount and company and company != slug:
            conn.execute(
                "UPDATE sources SET company = %s WHERE kind = 'board' AND name = %s AND slug = %s AND company <> %s",
                (company, ats, slug, company),
            )
    return added


def add_lists(conn: Connection, settings: Settings) -> int:
    """Insert a row for every registered list feed; returns how many were new."""
    added = 0
    for name, feed in feeds.lists_registry().items():
        cur = conn.execute(
            """
            INSERT INTO sources (kind, name, slug, company, public_use, complete, enabled, poll_every)
            VALUES ('list', %s, '', '', %s, false, %s, %s)
            ON CONFLICT (kind, name, slug) DO NOTHING
            """,
            (name, _use(feed.public_use), feed.default, settings.list_every),
        )
        added += cur.rowcount
    return added


def _use(value: str) -> str:
    """A feed's public_use, or 'forbidden' when it isn't one of the known values."""
    return value if value in feeds.PUBLIC_USE else "forbidden"


def sync_public_use(conn: Connection) -> list[int]:
    """Make every source's public_use match its feed's declaration; returns the ids of sources that changed."""
    changed = []
    for kind, registry in (("board", feeds.boards_registry()), ("list", feeds.lists_registry())):
        for name, feed in registry.items():
            rows = conn.execute(
                "UPDATE sources SET public_use = %s WHERE kind = %s AND name = %s AND public_use <> %s RETURNING id",
                (_use(feed.public_use), kind, name, _use(feed.public_use)),
            ).fetchall()
            changed += [r["id"] for r in rows]
    return changed


def boards_from_sqlite(path: Path) -> list[tuple[str, str, str]]:
    """(ats, slug, company) of every board in an old appa sqlite file, opened read-only."""
    uri = f"{path.resolve().as_uri()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        return [(str(a), str(s), str(c or "")) for a, s, c in db.execute("SELECT ats, slug, company FROM boards")]


def boards_from_csv(directory: Path = SEEDS_DIR) -> list[tuple[str, str, str]]:
    """(ats, slug, company) from every *.csv in the seeds folder (header: ats,slug,company)."""
    out = []
    for path in sorted(directory.glob("*.csv")) if directory.is_dir() else []:
        with path.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                out.append((row.get("ats") or "", row.get("slug") or "", row.get("company") or ""))
    return out


def discovered(listings) -> list[tuple[str, str, str]]:
    """Boards the links in these listings belong to (the posting link and any links in its hints)."""
    out = {}
    for x in listings:
        links = [x.url, *(x.hints.get("links") or "").split()]
        for link in links[:20]:
            if not link.lower().startswith(("http://", "https://")):
                continue
            found = feeds.board_of(link)
            if found and found not in out:
                out[found] = x.company
    return [(ats, slug, company) for (ats, slug), company in out.items()]
