"""Politeness: every request to a host waits its turn, and a host that says "slow down" is left alone.

The turns live in the fetch_limits table, so every poller process shares them: booking a turn moves the
host's next free slot forward by its gap (config.Settings.gap_for) using the database clock. A 429 pauses
the host for 10 minutes, twice as long for each further one without a good hour in between, up to a day (longer if
Retry-After says so), and the pause survives restarts. A host that refuses twice like that gets an hourly allowance,
which each refusal halves and each good hour raises again.
A 403 pauses it too when it comes with Retry-After or is the host's second 403 in the same read; a single bare
403 can just mean "wrong endpoint" (feeds then try another one on that host).

Some sites answer with a browser check instead ("enable JavaScript"). That isn't a rate limit, and appa doesn't
try to pass it: the host is paused, twice as long each time in a row (up to Settings.challenge_most), and until it gives
a good answer again only one request at a time goes out to it.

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
from psycopg.rows import tuple_row
from psycopg_pool import ConnectionPool

from appa.poller.config import Settings
from appa.sources import http

log = logging.getLogger(__name__)


class HostPaused(httpx.TransportError):
    """The host asked us to slow down (429/403) or showed a browser check, and its pause hasn't ended."""

    def __init__(self, message: str, left: float = 0, host: str = ""):
        """`left` is how many seconds the pause still lasts, `host` which host it is."""
        super().__init__(message)
        self.left, self.host = left, host


class Challenged(HostPaused):
    """The host answered with a browser check, which has just paused it."""


# One request is booked, unless the host is paused or has had its allowance (single job pages may use half of it, so
# that boards always get their turn). An hour that began after the last pause and had no refusal is a good one: it
# clears the refusals in a row, and raises the allowance by a quarter if half of it or more was used. After a week
# without a refusal both are forgotten: what a site allows changes.
_BOOK = """
    INSERT INTO fetch_limits AS f (host, next_at, asked) VALUES (%(host)s, now() + %(gap)s, 1)
    ON CONFLICT (host) DO UPDATE SET next_at = greatest(f.next_at, now()) + %(gap)s,
      paused_until = CASE WHEN f.challenges > 0 THEN now() + %(try)s ELSE f.paused_until END,
      asked = CASE WHEN f.hour_from <= now() - interval '1 hour' THEN 1 ELSE f.asked + 1 END,
      most = CASE WHEN f.hour_from <= now() - interval '1 hour' THEN greatest(f.most, f.asked) ELSE f.most END,
      hour_from = CASE WHEN f.hour_from <= now() - interval '1 hour' THEN now() ELSE f.hour_from END,
      refusals = CASE WHEN f.refused_until < now() - interval '7 days'
                        OR f.hour_from <= now() - interval '1 hour' AND f.refused_until <= f.hour_from THEN 0
                      ELSE f.refusals END,
      allowance = CASE WHEN f.refused_until < now() - interval '7 days' THEN NULL
                       WHEN f.hour_from <= now() - interval '1 hour' AND f.refused_until <= f.hour_from
                         AND f.asked >= f.allowance / 2.0 THEN ceil(f.allowance * 1.25)
                       ELSE f.allowance END
      WHERE f.paused_until <= now() AND (f.allowance IS NULL OR f.asked < ceil(f.allowance * %(part)s)
        OR f.hour_from <= now() - interval '1 hour' OR f.refused_until < now() - interval '7 days')
    RETURNING extract(epoch FROM (next_at - %(gap)s - now()))::float8, challenges
"""
# A host that has had its whole allowance rests until its hour is over, so that nothing is picked for it meanwhile.
_REST = """
    UPDATE fetch_limits SET paused_until = hour_from + interval '1 hour'
    WHERE host = %(host)s AND paused_until <= now() AND asked >= allowance AND hour_from > now() - interval '1 hour'
    RETURNING asked
"""
# Refusals that come while the pause after another still lasts were out together with it, and count as one with it.
# The first allowance is a share of the most the host accepted in an hour; each refusal after that halves it.
_REFUSED = """
    INSERT INTO fetch_limits AS f (host, paused_until, refusals, refused_until)
    VALUES (%(host)s, now() + greatest(%(min)s, %(asked)s), 1, now() + greatest(%(min)s, %(asked)s))
    ON CONFLICT (host) DO UPDATE SET
      (paused_until, refused_until, refusals, most, allowance) = (
        SELECT greatest(f.paused_until, f.refused_until, now() + n.length), greatest(f.refused_until, now() + n.length),
               f.refusals + n.counts, greatest(f.most, f.asked - 1),
               CASE WHEN n.counts = 0 THEN f.allowance
                    WHEN f.allowance IS NOT NULL THEN greatest(%(least)s, f.allowance / 2)
                    WHEN f.refusals > 0
                      THEN greatest(%(least)s, floor(greatest(f.most, f.asked - 1) * %(share)s))::int END
        FROM (SELECT c.counts, CASE WHEN c.counts = 1
                THEN greatest(least(%(min)s * power(2, least(f.refusals, 20)), %(most)s), %(asked)s)
                ELSE %(asked)s END AS length
              FROM (SELECT CASE WHEN f.refused_until > now() THEN 0 ELSE 1 END AS counts) c) n)
    RETURNING extract(epoch FROM paused_until - now())::float8, refusals, coalesce(allowance::text, 'not set')
"""


class Limiter:
    """Books turns per host in fetch_limits."""

    def __init__(self, pool: ConnectionPool, settings: Settings, sleep=time.sleep):
        """Use this pool's connections and these gaps and pauses. `sleep` waits for a turn (tests record it)."""
        self.pool = pool
        self.settings = settings
        self.sleep = sleep

    def _one(self, query: str, params: dict) -> tuple | None:
        """Run one statement; returns its first row."""
        with self.pool.connection() as conn:
            return conn.cursor(row_factory=tuple_row).execute(query, params).fetchone()

    def wait_turn(self, host: str, gap: float | None = None) -> int:
        """Block until this host's next free slot; raise HostPaused if the host is paused or has had its allowance for
        this hour. Returns how many browser checks in a row the host has shown. One that has shown any is paused for
        everyone else while this request is out (at most `challenge_try`), so that a host which still shows it is asked
        once, not by every worker. `gap` is the seconds between requests, when they are not the host's usual ones."""
        params = {
            "host": host,
            "gap": timedelta(seconds=self.settings.gap_for(host) if gap is None else gap),
            "try": self.settings.challenge_try,
            "part": 0.5 if READ.single else 1,
        }
        row = self._one(_BOOK, params)
        if row is None:
            if self._one(_REST, params):
                log.info("%s has had its allowance for this hour", host)
            raise HostPaused(f"{host} is paused", self.left(host), host)
        wait, challenges = row
        if wait > 0:
            self.sleep(wait)  # (a turn that was booked before the allowance ran out is still good)
            if not challenges and (left := self.left(host, refused=True)):
                raise HostPaused(f"{host} was paused while this request waited", left, host)
        return challenges

    def pause(self, host: str, seconds: float | None = None) -> None:
        """Leave a host that refused a request alone: min_pause, doubled for each refusal without a good hour in between
        up to refuse_most, or the `seconds` it asked for if that is more (up to max_pause). From the second such refusal
        on it also has an hourly allowance. Requests that were out together count as one refusal."""
        s = self.settings
        got = self._one(
            _REFUSED,
            {
                "host": host,
                "min": s.min_pause,
                "most": s.refuse_most,
                "asked": timedelta(seconds=min(seconds or 0, s.max_pause.total_seconds())),
                "share": s.allowance_share,
                "least": s.allowance_least,
            },
        )
        log.warning("pausing %s for %.0f s (refusal %d in a row, allowance %s an hour)", host, *got)

    def challenged(self, host: str, before: int, seconds: float | None = None) -> float:
        """Pause a host that showed a browser check, longer each time in a row, or for the `seconds` it asked for if
        that is more (up to max_pause); returns how many seconds are left. `before` is what wait_turn returned: of
        several requests that were out together, only the first counts."""
        s = self.settings
        asked = timedelta(seconds=min(seconds or 0, s.max_pause.total_seconds()))
        length = max(min(s.min_pause * 2 ** min(before, 20), s.challenge_most), asked)
        counted = self._one(
            """
            UPDATE fetch_limits SET challenges = challenges + 1, paused_until = greatest(paused_until, now() + %(len)s)
            WHERE host = %(host)s AND challenges = %(before)s RETURNING challenges
            """,
            {"host": host, "before": before, "len": length},
        )
        left = self.left(host)
        if counted:
            log.warning("%s shows a browser check (%d in a row): pausing it for %.0f s", host, counted[0], left)
        return left

    def answered(self, host: str, before: int, good: bool) -> None:
        """A host that had shown browser checks answered without one: let the next request go, and after a good
        answer forget the checks."""
        with self.pool.connection() as conn:
            conn.execute(
                """
                UPDATE fetch_limits SET paused_until = coalesce(refused_until, '-infinity'),
                  challenges = CASE WHEN %(good)s THEN 0 ELSE challenges END
                WHERE host = %(host)s AND challenges = %(before)s
                """,
                {"host": host, "before": before, "good": good},
            )

    def left(self, host: str, refused: bool = False) -> float:
        """How many seconds the host's pause still lasts; 0 when it isn't paused. `refused`: only a pause that the host
        itself caused counts, not a rest because its allowance was used."""
        row = self._one(
            "SELECT extract(epoch FROM paused_until - now())::float8 FROM fetch_limits WHERE host = %(host)s "
            "AND paused_until > now() AND (NOT %(refused)s OR refused_until > now() OR challenges > 0)",
            {"host": host, "refused": refused},
        )
        return row[0] if row else 0.0

    def paused(self, host: str) -> bool:
        """Whether the host is paused right now."""
        return self.left(host) > 0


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


# How a site says that its answer is a browser check: Cloudflare's header, and Amazon's.
_CHALLENGES = {"cf-mitigated": ("challenge",), "x-amzn-waf-action": ("challenge", "captcha")}


def is_challenge(response: httpx.Response) -> bool:
    """Whether the answer is a browser check, whatever its status."""
    return any(response.headers.get(name, "").strip().lower() in values for name, values in _CHALLENGES.items())


def about_one_page(response: httpx.Response, host: str) -> bool:
    """Whether a 403 is only about the page that was asked for. Workday's own server answers so, in JSON, for a posting
    that was taken down; a server that turns us away sends a web page."""
    kind = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    return response.status_code == 403 and host.endswith(SHARED_SERVERS) and kind == "application/json"


class _Read(threading.local):
    """What happened during the read running on this thread."""

    errors: int = 0
    forbidden: frozenset[str] = frozenset()  # hosts that answered 403 in this read
    single: bool = False  # it is about one job's page, not a board


READ = _Read()


def start_read(single: bool = False) -> None:
    """Forget errors from the previous read on this thread. `single`: what follows is about one job's page."""
    READ.errors, READ.single = 0, single
    READ.forbidden = frozenset()


def read_had_errors() -> bool:
    """Whether any request in this thread's current read failed (an error status or no answer)."""
    return READ.errors > 0


# Hosts where many companies share one server that rate-limits as a whole: every tenant on a Workday
# cluster (acme.wd5.myworkdayjobs.com, other.wd5.myworkdayjobs.com) takes turns as wd5.myworkdayjobs.com.
SHARED_SERVERS = ("myworkdayjobs.com", "myworkdaysite.com")
# Systems that refuse all their companies' sites together (six Eightfold sites answered 403 within 12 seconds of each
# other on 2026-12-31): every site takes turns under the system's own name. A 403 pauses all of them. A 429 pauses only
# the site that said it: NVIDIA's search did after three pages, while the others answered on.
ONE_LIMIT = ("eightfold.ai",)


def closed_sql(*hosts: str) -> str:
    """SQL: whether single job pages of any host in these columns or expressions must wait: it is paused, or they
    have had their half of its allowance, or it showed two or more browser checks in a row and its pause ended less than
    an hour ago. Its boards ask first then: each has many jobs, and one that is refused lets the others go before it
    (run.py). Ask for both names of a link: pace_key_sql() and site_sql()."""
    closed = """(SELECT f.host FROM fetch_limits f WHERE
        f.paused_until > now() - CASE WHEN f.challenges > 1 THEN interval '1 hour' ELSE interval '0' END
        OR (f.asked >= ceil(f.allowance * 0.5) AND f.hour_from > now() - interval '1 hour'))"""
    return "(" + " OR ".join(f"{host} IN {closed}" for host in hosts) + ")"  # read once, not for each job


def site_sql(url: str) -> str:
    """SQL: the host of the link in column `url`. A site of ONE_LIMIT can be paused by itself."""
    return f"lower(split_part({url}, '/', 3))"


def pace_key_sql(url: str) -> str:
    """pace_key() for a query: an SQL expression for the host the link in column `url` takes turns under. Plain
    string functions, because the describe queue runs it on every waiting job (a regexp took 20 seconds on 80,000)."""
    host = site_sql(url)
    shared = " ".join(
        f"WHEN right({host}, {len(s) + 1}) = '.{s}' THEN split_part({host}, '.', -3) || '.{s}'" for s in SHARED_SERVERS
    )
    shared += "".join(f" WHEN right({host}, {len(s) + 1}) = '.{s}' THEN '{s}'" for s in ONE_LIMIT)
    return f"CASE {shared} ELSE {host} END"


def pace_key(host: str) -> str:
    """The name a host takes turns under: the shared server for multi-company hosts, the
    system for one with a single limit, else the host."""
    host = host.lower()
    for suffix in SHARED_SERVERS:
        if host.endswith("." + suffix):
            parts = host.split(".")
            return ".".join(parts[-3:])
    for suffix in ONE_LIMIT:
        if host.endswith("." + suffix):
            return suffix
    return host


def left_after(limiter: Limiter, e: BaseException) -> float:
    """How many seconds to leave a source alone after this failure of its host: what is left of the host's pause."""
    if isinstance(e, HostPaused):
        return e.left
    if isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 429:
        host = (e.request.url.host or "").lower()
        return max(limiter.left(host), limiter.left(pace_key(host)), limiter.settings.min_pause.total_seconds())
    return 0


class PoliteTransport(httpx.BaseTransport):
    """An httpx transport that books a turn per request and pauses hosts that answer 429, 403 or a browser check."""

    def __init__(self, limiter: Limiter, inner: httpx.BaseTransport | None = None):
        """Wrap `inner` (a real HTTP transport by default)."""
        self.limiter = limiter
        self.inner = inner or httpx.HTTPTransport()
        self.previous: httpx.BaseTransport | None = None

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Wait for the host's turn, send, and note failures and slow-down answers. A browser check is raised as
        Challenged: some come with a 2xx status, and a feed would take the page for its answer."""
        site = (request.url.host or "").lower()
        host = pace_key(site)
        try:
            if host in ONE_LIMIT and site != host:
                self.limiter.wait_turn(site, 0)  # the company's own pause and allowance; the turns are the system's
            challenges = self.limiter.wait_turn(host)
            response = self.inner.handle_request(request)
            wait = retry_after(response.headers.get("retry-after"))
            if is_challenge(response):
                response.close()
                raise Challenged(f"{host} shows a browser check", self.limiter.challenged(host, challenges, wait))
        except Exception:
            READ.errors += 1
            raise
        one_page = about_one_page(response, host)
        if response.status_code == 429 or (
            response.status_code == 403 and not one_page and (wait is not None or host in READ.forbidden)
        ):
            self.limiter.pause(site if response.status_code == 429 and host in ONE_LIMIT else host, wait)
        elif challenges:
            self.limiter.answered(host, challenges, response.is_success or response.is_redirect or one_page)
        if response.status_code == 403 and not one_page:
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
