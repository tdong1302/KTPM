"""Single-process in-memory rate limiter with bounded, expiring state."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from math import ceil
from threading import Lock

from app.application.rate_limiting import RateLimitDecision, RateLimitPolicy


@dataclass
class _Window:
    count: int
    reset_at: float


class InMemoryRateLimiter:
    """Thread-safe fixed-window limiter for the current one-process deployment.

    Entries expire at the end of their policy window. If the hard state bound is reached,
    expired entries are removed first and the least-recently-used entry is evicted only as
    a final safeguard. State is intentionally local to one Python process.
    """

    def __init__(self, clock: Callable[[], float], *, max_entries: int = 10_000) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be positive")
        self._clock = clock
        self._max_entries = max_entries
        self._entries: OrderedDict[tuple[str, str], _Window] = OrderedDict()
        self._lock = Lock()

    @property
    def entry_count(self) -> int:
        with self._lock:
            return len(self._entries)

    def check(self, policy: RateLimitPolicy, key: str) -> RateLimitDecision:
        if not key:
            raise ValueError("rate-limit key must not be empty")

        now = self._clock()
        entry_key = (policy.name, key)
        with self._lock:
            window = self._entries.get(entry_key)
            if window is not None and window.reset_at <= now:
                del self._entries[entry_key]
                window = None

            if window is None:
                self._make_room(now)
                window = _Window(count=0, reset_at=now + policy.window_seconds)
                self._entries[entry_key] = window
            else:
                self._entries.move_to_end(entry_key)

            if window.count >= policy.limit:
                return RateLimitDecision(
                    allowed=False,
                    remaining=0,
                    retry_after_seconds=max(1, ceil(window.reset_at - now)),
                )

            window.count += 1
            return RateLimitDecision(
                allowed=True,
                remaining=policy.limit - window.count,
                retry_after_seconds=0,
            )

    def _make_room(self, now: float) -> None:
        if len(self._entries) < self._max_entries:
            return
        expired = [key for key, window in self._entries.items() if window.reset_at <= now]
        for key in expired:
            del self._entries[key]
        if len(self._entries) >= self._max_entries:
            self._entries.popitem(last=False)
