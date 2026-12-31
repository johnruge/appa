"""The only way into the API: who is asking, limits, headers and logs.

- Every route must be on PUBLIC (with its own rate limits) or PROTECTED (needs an account). The app
  refuses to start if one isn't, so a new route is private unless someone decides otherwise.
- A visitor is their address grouped by /24 (IPv4) or /64 (IPv6). X-Forwarded-For is believed only
  when the request came straight from the proxy hop named in TRUSTED_PROXY (Caddy).
- Only the methods on the lists are answered: GET everywhere, and POST for /api/match and /mcp, which change nothing (a
  résumé is too long, and too private, for an address). There are no CORS headers at all: the page is served from the same
  origin, and other sites' pages can't send JSON here.
- Errors never reveal internals. Logs hold the method, the route's pattern, the status and the time:
  never the query string, never an address, never a body.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import re
import time
import traceback
from dataclasses import dataclass, field

from fastapi.routing import APIRoute
from starlette.datastructures import MutableHeaders

from appa.web import replies
from appa.web.limits import Limiter
from appa.web.metrics import Metrics

log = logging.getLogger("appa.web")

MINUTE, DAY = 60, 86_400

# Every route that needs no account, and how often one visitor may use it: (requests, per seconds).
PUBLIC: dict[str, tuple[tuple[int, int], ...]] = {
    "GET /api/jobs": ((120, MINUTE), (5_000, DAY)),
    "GET /api/jobs/{id}": ((120, MINUTE), (5_000, DAY)),
    "GET /api/facets": ((120, MINUTE), (5_000, DAY)),
    "GET /api/places": ((30, MINUTE), (1_000, DAY)),
    "GET /api/stats": ((30, MINUTE),),
    "GET /health": ((60, MINUTE),),
    # Costly (up to a second of the processor). Every change of a filter or page asks again.
    "POST /api/match": ((20, MINUTE), (400, DAY)),
    # People's AI agents. Each tool they call also spends the allowance of the address above that does the same.
    "POST /mcp": ((60, MINUTE), (2_000, DAY)),
}
# Routes that need an account. There are no accounts yet, so these are always refused.
PROTECTED: frozenset[str] = frozenset()
# Any request at all, per visitor: generous, because the costly routes have their own limits.
OVERALL = (300, MINUTE)

MAX_QUERY_BYTES = 2048
UNLOGGED = frozenset({"/health"})  # the container health check would drown the log

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}


class RouteNotListed(RuntimeError):
    """A route is on neither the public nor the protected list."""


def trusted_from_env(value: str | None = None) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    """The proxy hops whose X-Forwarded-For we believe, from TRUSTED_PROXY (comma list of IPs or networks)."""
    raw = os.environ.get("TRUSTED_PROXY", "") if value is None else value
    out = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            net = ipaddress.ip_network(part, strict=False)
        except ValueError:
            raise ValueError("TRUSTED_PROXY must be IP addresses or networks, separated by commas") from None
        if net.prefixlen == 0:
            raise ValueError("TRUSTED_PROXY must not trust every address")
        out.append(net)
    return tuple(out)


def _header(scope, name: bytes) -> str:
    """One request header's value (repeated headers joined by commas), or ''."""
    values = [v.decode("latin-1") for k, v in scope.get("headers", ()) if k == name]
    return ",".join(values)


def client_key(scope, trusted=()) -> str:
    """Who is asking, for rate limits: the address's /24 (IPv4) or /64 (IPv6), or 'unknown'."""
    peer = (scope.get("client") or ("", 0))[0] or ""
    raw = peer
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        peer_ip = None
    if peer_ip is not None and any(peer_ip in net for net in trusted):
        forwarded = _header(scope, b"x-forwarded-for")
        if forwarded:
            # Caddy writes the real address last; anything earlier could be forged by the visitor.
            raw = forwarded.rsplit(",", 1)[-1].strip()
    try:
        ip = ipaddress.ip_address(raw.split("%", 1)[0])
    except ValueError:
        return "unknown"
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    prefix = 24 if ip.version == 4 else 64  # one home or office usually owns a whole /24 or /64
    return str(ipaddress.ip_network(f"{ip}/{prefix}", strict=False))


@dataclass
class _Route:
    """A route's pattern, its compiled path, and whether it is public."""

    name: str  # "GET /api/jobs/{id}"
    method: str  # "GET"
    path: str  # "/api/jobs/{id}"
    regex: re.Pattern
    public: bool
    limits: list[Limiter] = field(default_factory=list)


def check_routes(app, public=None, protected=None) -> list[_Route]:
    """Every route of the app with its list; raises RouteNotListed if one is on neither list."""
    public = PUBLIC if public is None else public
    protected = PROTECTED if protected is None else protected
    out, problems = [], []
    for route in app.router.routes:
        if not isinstance(route, APIRoute):
            problems.append(f"{getattr(route, 'path', route)!s} is not an API route on the public list")
            continue
        for method in sorted(route.methods):
            name = f"{method} {route.path}"
            if name in public:
                if not public[name]:
                    problems.append(f"{name} is public but has no rate limit")
                    continue
                limits = [Limiter(n, per) for n, per in public[name]]
                out.append(_Route(name, method, route.path, route.path_regex, True, limits))
            elif name in protected:
                out.append(_Route(name, method, route.path, route.path_regex, False))
            else:
                problems.append(f"{name} is on neither the public nor the protected list")
    if problems:
        raise RouteNotListed("; ".join(problems))
    return out


def _where(exc: BaseException) -> str:
    """Where an exception was raised (file:line in our code), for the server log only."""
    frames = traceback.extract_tb(exc.__traceback__)
    ours = [f for f in frames if "/appa/" in f.filename] or frames
    if not ours:
        return "?"
    f = ours[-1]
    return f"{f.filename.rsplit('/appa/', 1)[-1]}:{f.lineno}"


def _slow_down(per: int):
    """The reply to a visitor who has used up an allowance."""
    if per >= DAY:
        message = "Too many requests today. Try again tomorrow."
    else:
        message = "Too many requests. Wait a minute and try again."
    return replies.error(429, "slow_down", message, {"Retry-After": str(min(per, 3600))})


class Door:
    """ASGI middleware around the FastAPI app: the route lists, limits, headers, error hiding, logs."""

    def __init__(self, app, trusted=(), metrics: Metrics | None = None, public=None, protected=None, overall=OVERALL):
        """Wrap app; refuses (RouteNotListed) if any of its routes isn't listed."""
        self.app = app
        self.routes = check_routes(app, public, protected)
        self.trusted = tuple(trusted)
        self.metrics = metrics or Metrics()
        self.overall = Limiter(*overall)

    def _gate(self, scope) -> tuple[object | None, str]:
        """(a refusal to send, or None to go on; the route's pattern for the log)."""
        path = scope["path"]
        here = [r for r in self.routes if r.regex.match(path)]
        route = next((r for r in here if r.method == scope["method"]), None)
        if route is None and (here or scope["method"] != "GET"):
            allow = ", ".join(sorted({r.method for r in here})) or "GET"
            message = f"Only {allow} is supported here."
            return replies.error(405, "method_not_allowed", message, {"Allow": allow}), "-"
        if len(scope.get("query_string", b"")) > MAX_QUERY_BYTES:
            return replies.error(414, "too_long", "The address is too long. Use fewer or shorter filters."), "-"
        key = client_key(scope, self.trusted)
        if not self.overall.allow(key):
            return _slow_down(int(self.overall.per)), "-"
        if route is None:
            return replies.error(404, "not_found", "There is nothing here."), "-"
        if not route.public:
            return replies.error(401, "account_needed", "This needs an account."), route.path
        for limiter in route.limits:
            if not limiter.allow(key):
                return _slow_down(int(limiter.per)), route.path
        return None, route.path

    def _spend(self, scope, name: str) -> bool:
        """Spend one request of this visitor's allowance for another route ("GET /api/jobs"); False when it is used up.
        /mcp answers what other routes do, and must not be a way around their limits."""
        key = client_key(scope, self.trusted)
        route = next(r for r in self.routes if r.name == name)
        return all(limiter.allow(key) for limiter in route.limits)

    async def __call__(self, scope, receive, send):
        """Answer one connection event: HTTP requests go through the checks; lifespan passes straight on."""
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":  # no websockets
            await send({"type": "websocket.close", "code": 1008})
            return
        start = time.perf_counter()
        state = {"status": 500, "started": False}

        async def send_safely(message):
            """Add the security headers, drop any CORS or Server header, and note the status."""
            if message["type"] == "http.response.start":
                state["status"], state["started"] = message["status"], True
                message["headers"] = list(message.get("headers", ()))
                headers = MutableHeaders(raw=message["headers"])
                for name in list(headers.keys()):
                    if name.startswith("access-control-") or name == "server":
                        del headers[name]
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
                if "cache-control" not in headers:
                    headers["Cache-Control"] = replies.NO_STORE
            await send(message)

        pattern = "-"
        try:
            refusal, pattern = self._gate(scope)
            if refusal is not None:
                await refusal(scope, receive, send_safely)
            else:
                scope["appa.spend"] = lambda name: self._spend(scope, name)
                await self.app(scope, receive, send_safely)
        except Exception as exc:  # the reply says nothing; the log says what and where, never the request
            log.error("request failed: %s at %s (%s)", type(exc).__name__, _where(exc), pattern)
            if not state["started"]:
                await replies.error(500, "internal", "Something went wrong.")(scope, receive, send_safely)
        finally:
            ms = (time.perf_counter() - start) * 1000
            self.metrics.record(state["status"], ms)
            if scope.get("path") not in UNLOGGED:
                log.info("%s %s %d %.1fms", scope.get("method", "-"), pattern, state["status"], ms)
