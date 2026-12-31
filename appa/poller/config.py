"""The poller's settings: how often to read, how hard to push each host. Defaults here; a few can be
changed with environment variables (POLL_*). Nothing secret lives here."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import timedelta


def _num(name: str, default: float) -> float:
    """A positive number from the environment, or the default when it's unset or not a positive number."""
    raw = os.environ.get(name, "").strip()
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


# Seconds between two requests to the same host, shared by every poller process (fetch_limits).
# The first entry whose suffix matches the host wins; DEFAULT_GAP otherwise.
HOST_GAPS = (
    ("greenhouse.io", 0.5),
    ("lever.co", 0.5),
    ("ashbyhq.com", 0.5),
    ("myworkdayjobs.com", 2.0),
    ("myworkdaysite.com", 2.0),
    ("oraclecloud.com", 2.0),
    ("eightfold.ai", 3.0),  # for all its companies together; about two requests a second made it refuse them all
)

# Board ATSs whose read stops at a fixed number of rows (the feed reads at most MAX_PAGES pages of PAGE rows,
# per appa/feeds/boards/<ats>.py). A read that comes near the cap may be missing jobs, so it never closes
# anything. Workday isn't here: its feed says itself whether paging reached the end (workday.read().complete).
READ_CAPS = {
    "adp_workforce_now": 20 * 50,
    "eightfold": 10 * 50,
    "hireology": 100 * 50,
    "join_com": 5 * 50,
    "lever": 100 * 50,
    "lever_eu": 100 * 50,
    "manatal": 100 * 50,
    "oracle_hcm": 50 * 40,
    "phenom": 50 * 50,
}
# A read with at least this share of its cap counts as cut short (feeds drop a few malformed rows per page).
CAP_MARGIN = 0.9


@dataclass
class Settings:
    """Everything the poll loop and the savers read. Tests build one with small numbers."""

    board_every: timedelta = field(default_factory=lambda: timedelta(hours=_num("POLL_BOARD_EVERY_HOURS", 6)))
    list_every: timedelta = field(default_factory=lambda: timedelta(hours=_num("POLL_LIST_EVERY_HOURS", 2)))
    workers: int = field(default_factory=lambda: int(_num("POLL_WORKERS", 8)))
    batch: int = 64  # sources picked per round
    lease: timedelta = timedelta(minutes=30)  # a picked source isn't picked again by anyone for this long
    max_results: int = 5000  # per read, a safety cap
    # Jobs whose own posted date is older than this are never saved: the board holds what went up recently.
    max_age: timedelta = field(default_factory=lambda: timedelta(days=_num("POLL_MAX_AGE_DAYS", 90)))
    retry_pauses: tuple[float, ...] = (2.0, 8.0)  # seconds before each retry of a failed read
    disable_after: int = 10  # failures in a row before a source is set aside
    reprobe_every: timedelta = timedelta(days=7)  # how often a set-aside source is tried again
    max_backoff: timedelta = timedelta(hours=24)  # longest wait after failures
    default_gap: float = field(default_factory=lambda: _num("POLL_HOST_GAP_SECONDS", 1.0))
    host_gaps: tuple[tuple[str, float], ...] = HOST_GAPS
    min_pause: timedelta = timedelta(minutes=10)  # after a 429 or 403 from a host
    refuse_most: timedelta = timedelta(days=1)  # min_pause doubles for each refusal in a row, up to this
    allowance_share: float = 0.8  # of what a host accepted in an hour before it refused: its allowance from then on
    allowance_least: int = 5  # an hour
    max_pause: timedelta = timedelta(hours=6)  # a Retry-After longer than this is cut to this
    challenge_most: timedelta = timedelta(days=1)  # a browser check: min_pause, doubled for each in a row, up to this
    challenge_try: timedelta = timedelta(minutes=3)  # then one request may be out at a time, for at most this long
    pause_spread: timedelta = timedelta(minutes=5)  # a paused host's sources come back over this long, not at once
    describe_batch: int = 100  # posting texts fetched per pass of the queue
    # Of those, at most this many from one host, so a slow host doesn't hold up the rest. At Workday's gap of 2 seconds
    # 15 make a pass last about half a minute, and the points and re-tag queues wait that long for their next turn.
    describe_per_host: int = 15
    describe_tries: int = 4  # attempts before a job's text is given up on...
    describe_again: timedelta = timedelta(days=7)  # ...and a job that only waits for it is then asked for this often
    check_batch: int = 50  # direct link checks per round
    check_every: timedelta = timedelta(days=7)
    retag_batch: int = 500
    drop_batch: int = 1000  # jobs of levels appa doesn't keep that are dropped per pass
    points_batch: int = 2000  # postings whose main points are picked per pass (about half a second)
    points_rest: timedelta = timedelta(minutes=1)  # once every posting has its points, look for new ones this often
    match_batch: int = 1000  # jobs whose words are written for résumé matching per pass (under a second)
    match_rest: timedelta = timedelta(minutes=1)  # once every job has its row, look for new ones this often
    match_sweep: timedelta = timedelta(hours=1)  # rows of closed jobs are removed this often
    title_batch: int = 256  # titles the language model reads per pass (about 2 seconds)
    read_batch: int = 32  # jobs the language model reads per pass (about 3 seconds on the server)
    words_every: timedelta = timedelta(minutes=10)  # appa.search.refresh_words at most this often
    idle_sleep: float = 30.0  # seconds the loop sleeps when nothing is due

    def gap_for(self, host: str) -> float:
        """Seconds to leave between requests to this host."""
        host = host.lower()
        for suffix, gap in self.host_gaps:
            if host == suffix or host.endswith("." + suffix):
                return gap
        return self.default_gap
