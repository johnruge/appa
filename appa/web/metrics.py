"""Counters for /api/stats: requests, errors and latency since the process started.

Latency goes into fixed buckets (each about 20% wider than the last, from 0.25 ms to about 60 s), so
p50 and p95 cover every request since start in constant memory. A percentile is reported as the upper
edge of its bucket, so it is accurate to about 20%.
"""

from __future__ import annotations

import bisect
import threading
import time
from datetime import UTC, datetime

EDGES = tuple(round(0.25 * 1.2**i, 3) for i in range(70))  # ms; the last is about 80 s


class Metrics:
    """Request counts by outcome and a latency histogram, since start."""

    def __init__(self):
        """Start counting from zero, now."""
        self.started_at = datetime.now(UTC)
        self._start = time.monotonic()
        self._lock = threading.Lock()
        self.requests = 0
        self.client_errors = 0  # 4xx other than 429
        self.rate_limited = 0  # 429
        self.errors = 0  # 5xx
        self._buckets = [0] * (len(EDGES) + 1)

    def record(self, status: int, ms: float) -> None:
        """Count one finished request with its status and how long it took."""
        i = bisect.bisect_left(EDGES, ms)
        with self._lock:
            self.requests += 1
            if status == 429:
                self.rate_limited += 1
            elif 400 <= status < 500:
                self.client_errors += 1
            elif status >= 500:
                self.errors += 1
            self._buckets[i] += 1

    def percentile(self, p: float) -> float | None:
        """The latency (ms) that fraction p of requests finished within; None before any request."""
        with self._lock:
            total = sum(self._buckets)
            if not total:
                return None
            want, seen = p * total, 0
            for i, n in enumerate(self._buckets):
                seen += n
                if seen >= want:
                    return EDGES[i] if i < len(EDGES) else EDGES[-1]
        return EDGES[-1]

    def snapshot(self) -> dict:
        """The counters as JSON-ready values."""
        return {
            "started_at": self.started_at.isoformat(),
            "uptime_s": int(time.monotonic() - self._start),
            "requests": self.requests,
            "errors": self.errors,
            "client_errors": self.client_errors,
            "rate_limited": self.rate_limited,
            "latency_ms": {"p50": self.percentile(0.5), "p95": self.percentile(0.95)},
        }
