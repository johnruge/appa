"""How often each visitor may ask: a token bucket per visitor, kept in memory.

A visitor gets `n` requests at once and `n` more spread over each period. At most MAX_TRACKED visitors
are remembered; when that fills up, visitors idle long enough to be full again are forgotten first, and
if none are, the one idle longest. Refusing newcomers instead would let one person with many addresses
lock everybody out.
"""

from __future__ import annotations

import threading
import time

MAX_TRACKED = 10_000


class Limiter:
    """A token bucket per key: n requests at once, refilled at n per `per` seconds."""

    def __init__(self, n: int, per: float, clock=time.monotonic, max_tracked: int = MAX_TRACKED):
        """Allow n requests at once and n more over each `per` seconds."""
        if n < 1 or per <= 0:
            raise ValueError("a limit needs n >= 1 and a positive period")
        self.n, self.per, self.clock, self.max_tracked = n, float(per), clock, max_tracked
        self._rate = n / self.per  # tokens per second
        self._seen: dict[str, list[float]] = {}  # key -> [tokens, last time]
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        """Spend one request for key; False when its allowance is used up."""
        now = self.clock()
        with self._lock:
            entry = self._seen.get(key)
            if entry is None:
                if len(self._seen) >= self.max_tracked:
                    self._make_room(now)
                entry = self._seen[key] = [float(self.n), now]
            tokens = min(self.n, entry[0] + (now - entry[1]) * self._rate)
            entry[1] = now
            if tokens < 1:
                entry[0] = tokens
                return False
            entry[0] = tokens - 1
            return True

    def _make_room(self, now: float) -> None:
        """Forget visitors idle a whole period (their bucket is full anyway); else the one idle longest."""
        idle = [k for k, (_, last) in self._seen.items() if now - last >= self.per]
        for k in idle:
            del self._seen[k]
        if len(self._seen) >= self.max_tracked:
            oldest = min(self._seen, key=lambda k: self._seen[k][1])
            del self._seen[oldest]

    def __len__(self) -> int:
        """How many visitors are remembered."""
        return len(self._seen)
