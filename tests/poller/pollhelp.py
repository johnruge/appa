"""Helpers for poller tests: a hand-moved clock, fake feeds, and shortcuts for sources and reads."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import httpx

from appa.feeds import BoardFeed, ListFeed, Listing


class Clock:
    """A clock tests move by hand."""

    def __init__(self):
        """Start a minute from now, so rows the database dates with now() are already due."""
        self.now = datetime.now(UTC).replace(microsecond=0) + timedelta(minutes=1)

    def __call__(self) -> datetime:
        """The current fake time."""
        return self.now

    def advance(self, **delta) -> datetime:
        """Move forward (hours=..., days=...)."""
        self.now += timedelta(**delta)
        return self.now


class FakeBoard:
    """A board feed whose postings each test sets: `board.jobs[slug] = [...]`, or an exception to raise."""

    def __init__(self, ats: str = "fakeats", public_use: str = "allowed"):
        """Register nothing yet; `feed` is the BoardFeed to register."""
        self.jobs: dict[str, list[Listing] | Exception] = {}
        self.calls: list[str] = []
        self.feed = BoardFeed(
            ats=ats, fetch=self.fetch, board_of=lambda url: None, describe=self.describe, public_use=public_use
        )
        self.texts: dict[str, str] = {}

    def fetch(self, slug, opts=None):
        """Return (or raise) what the test set for this slug."""
        self.calls.append(slug)
        got = self.jobs.get(slug, [])
        if callable(got):
            return got()
        if isinstance(got, Exception):
            raise got
        return list(got)

    def describe(self, listing: Listing) -> str:
        """The text the test set for this link."""
        if listing.url not in self.texts:
            raise httpx.ConnectError("no text")
        return self.texts[listing.url]


class FakeList:
    """A list feed whose rows each test sets."""

    def __init__(self, name: str = "fakelist", public_use: str = "allowed"):
        """`feed` is the ListFeed to register."""
        self.rows: list[Listing] = []
        self.feed = ListFeed(
            name=name, description="test list", fetch=lambda opts: list(self.rows), public_use=public_use
        )


def gh(n: int, company: str = "Acme", title: str | None = None, **kw) -> Listing:
    """A Greenhouse-style listing with job ID n."""
    return Listing(
        company=company,
        title=title or f"Software Engineer, Team {n}",
        url=f"https://job-boards.greenhouse.io/{re.sub(r'[^a-z0-9]', '', company.lower())}/jobs/{n}",
        location=kw.pop("location", "New York, NY"),
        ats="greenhouse",
        ats_job_id=str(n),
        **kw,
    )


def add_board(pg, slug: str = "acme", ats: str = "fakeats", public_use: str = "allowed", complete: bool = True) -> int:
    """Insert a board source directly; returns its id."""
    with pg.connect("poller") as c:
        return c.execute(
            "INSERT INTO sources (kind, name, slug, company, public_use, complete) VALUES ('board', %s, %s, %s, %s, %s) "
            "RETURNING id",
            (ats, slug, slug.title(), public_use, complete),
        ).fetchone()["id"]


def add_list(pg, name: str = "fakelist", public_use: str = "allowed") -> int:
    """Insert a list source directly; returns its id."""
    with pg.connect("poller") as c:
        return c.execute(
            "INSERT INTO sources (kind, name, public_use, complete, poll_every) VALUES ('list', %s, %s, false, "
            "'2 hours') RETURNING id",
            (name, public_use),
        ).fetchone()["id"]


def read(poller, source_id: int) -> dict | None:
    """Run one read of a source, as the loop would."""
    with poller.pool.connection() as c:
        src = c.execute("SELECT * FROM sources WHERE id = %s", (source_id,)).fetchone()
    return poller.run_source(src)


def jobs(pg) -> dict[str, dict]:
    """Every job by key."""
    with pg.connect("poller") as c:
        return {r["key"]: r for r in c.execute("SELECT * FROM jobs ORDER BY id")}
