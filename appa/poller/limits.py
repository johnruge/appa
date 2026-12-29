"""Politeness: every request to a host waits its turn, and a host that says "slow down" is left alone.

The turns live in the fetch_limits table, so every poller process shares them: booking a turn moves the
host's next free slot forward by its gap (config.Settings.gap_for) using the database clock. A 429 pauses
the host for at least 10 minutes (longer if Retry-After says so), and the pause survives restarts. A 403
pauses it too when it comes with Retry-After or is the host's second 403 in the same read; a single bare
403 can just mean "wrong endpoint" (feeds then try another one on that host).

All of appa's requests go through appa/sources/http.py. `install()` puts a `PoliteTransport` under it, so
every feed's request, and every redirect hop, books a turn first. The transport also notes, per thread,
whether any request in the current read failed, so a read cut short by an error never closes jobs.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta
from email.utils import parsedate_to_datetime

import httpx
from psycopg_pool import ConnectionPool

from appa.poller.config import Settings
from appa.sources import http

log = logging.getLogger(__name__)


class HostPaused(httpx.TransportError):
    """The host asked us to slow down (429/403) and its pause hasn't ended."""


class Limiter:
    """Books turns per host in fetch_limits."""

    def __init__(self, pool: ConnectionPool, settings: Settings, sleep=time.sleep):
        """Use this pool's connections and these gaps and pauses. `sleep` waits for a turn (tests record it)."""
        self.pool = pool
        self.settings = settings
        self.sleep = sleep

    def wait_turn(self, host: str) -> None:
        """Block until this host's next free slot; raise HostPaused if the host is paused."""
        gap = timedelta(seconds=self.settings.gap_for(host))
        with self.pool.connection() as conn:
            row = conn.execute(
                """
                INSERT INTO fetch_limits AS f (host, next_at) VALUES (%(host)s, now() + %(gap)s)
                ON CONFLICT (host) DO UPDATE SET next_at = greatest(f.next_at, now()) + %(gap)s
                  WHERE f.paused_until <= now()
                RETURNING extract(epoch FROM (next_at - %(gap)s - now()))::float8 AS wait
                """,
                {"host": host, "gap": gap},
            ).fetchone()
            if row is None:
                raise HostPaused(f"{host} is paused")
        wait = _get(row, "wait")
        if wait > 0:
            self.sleep(wait)

    def pause(self, host: str, seconds: float | None = None) -> None:
        """Leave this host alone for at least min_pause (or `seconds`, up to max_pause)."""
        s = self.settings
        length = max(s.min_pause.total_seconds(), min(seconds or 0, s.max_pause.total_seconds()))
        with self.pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO fetch_limits AS f (host, paused_until) VALUES (%(host)s, now() + %(len)s)
                ON CONFLICT (host) DO UPDATE SET paused_until = greatest(f.paused_until, now() + %(len)s)
                """,
                {"host": host, "len": timedelta(seconds=length)},
            )
        log.warning("pausing %s for %.0f s", host, length)

    def paused(self, host: str) -> bool:
        """Whether the host is paused right now."""
        with self.pool.connection() as conn:
            row = conn.execute("SELECT paused_until > now() AS p FROM fetch_limits WHERE host = %s", (host,)).fetchone()
        return bool(row and _get(row, "p"))


def _get(row, name: str):
    """A column from a row that may be a dict or a tuple."""
    return row[name] if isinstance(row, dict) else row[0]


def retry_after(value: str | None) -> float | None:
    """Seconds from a Retry-After header (a number or an HTTP date); None when missing or unreadable."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, when.timestamp() - time.time())


class _Read(threading.local):
    """What happened during the read running on this thread."""

    errors: int = 0
    forbidden: frozenset[str] = frozenset()  # hosts that answered 403 in this read


READ = _Read()


def start_read() -> None:
    """Forget errors from the previous read on this thread."""
    READ.errors = 0
    READ.forbidden = frozenset()


def read_had_errors() -> bool:
    """Whether any request in this thread's current read failed (an error status or no answer)."""
    return READ.errors > 0


# Hosts where many companies share one server that rate-limits as a whole: every tenant on a Workday
# cluster (acme.wd5.myworkdayjobs.com, other.wd5.myworkdayjobs.com) takes turns as wd5.myworkdayjobs.com.
SHARED_SERVERS = ("myworkdayjobs.com", "myworkdaysite.com")


def pace_key_sql(url: str) -> str:
    """pace_key() for a query: an SQL expression for the host the link in column `url` takes turns under. Plain
    string functions, because the describe queue runs it on every waiting job (a regexp took 20 seconds on 80,000)."""
    host = f"lower(split_part({url}, '/', 3))"
    shared = " ".join(
        f"WHEN right({host}, {len(s) + 1}) = '.{s}' THEN split_part({host}, '.', -3) || '.{s}'" for s in SHARED_SERVERS
    )
    return f"CASE {shared} ELSE {host} END"


def pace_key(host: str) -> str:
    """The name a host takes turns under: the shared server for multi-company hosts, else the host."""
    host = host.lower()
    for suffix in SHARED_SERVERS:
        if host.endswith("." + suffix):
            parts = host.split(".")
            return ".".join(parts[-3:])
    return host


class PoliteTransport(httpx.BaseTransport):
    """An httpx transport that books a turn per request and pauses hosts that answer 429 or 403."""

    def __init__(self, limiter: Limiter, inner: httpx.BaseTransport | None = None):
        """Wrap `inner` (a real HTTP transport by default)."""
        self.limiter = limiter
        self.inner = inner or httpx.HTTPTransport()
        self.previous: httpx.BaseTransport | None = None

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Wait for the host's turn, send, and note failures and slow-down answers."""
        host = pace_key(request.url.host or "")
        try:
            self.limiter.wait_turn(host)
            response = self.inner.handle_request(request)
        except Exception:
            READ.errors += 1
            raise
        wait = retry_after(response.headers.get("retry-after"))
        if response.status_code == 429 or (
            response.status_code == 403 and (wait is not None or host in READ.forbidden)
        ):
            self.limiter.pause(host, wait)
        elif response.status_code == 403:
            # One 403 may only mean "not this endpoint" (Eightfold's old API on tenants that moved to the new
            # one, and the feed then asks the same host again). A second one, or one with Retry-After, pauses.
            READ.forbidden = READ.forbidden | {host}
        if response.status_code >= 400:
            READ.errors += 1
        return response

    def close(self) -> None:
        """Kept open: http.py opens and closes a client per request, but this transport is shared."""

    def shutdown(self) -> None:
        """Really close the wrapped transport."""
        self.inner.close()


def install(limiter: Limiter) -> PoliteTransport:
    """Route every request made through appa/sources/http.py through a PoliteTransport. Whatever transport was
    there (a test's mock) becomes the inner one, and comes back with uninstall()."""
    previous = http._transport
    inner = previous.inner if isinstance(previous, PoliteTransport) else previous
    transport = PoliteTransport(limiter, inner)
    transport.previous = previous
    http._transport = transport
    return transport


def uninstall(transport: PoliteTransport) -> None:
    """Put back the transport that was there before install(), closing the real one we opened."""
    if http._transport is transport:
        http._transport = transport.previous
    if transport.previous is None:
        transport.shutdown()
