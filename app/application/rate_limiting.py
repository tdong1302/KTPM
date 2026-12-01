"""Framework-free rate-limiting port used by the API abuse-protection adapter."""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class RateLimitPolicy:
    """A fixed-window policy with a bounded, low-cardinality name."""

    name: str
    limit: int
    window_seconds: float

    def __post_init__(self) -> None:
        if not self.name or self.limit < 1 or self.window_seconds <= 0:
            raise ValueError("rate-limit policy requires a name and positive limits")


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    remaining: int
    retry_after_seconds: int


@runtime_checkable
class RateLimiter(Protocol):
    def check(self, policy: RateLimitPolicy, key: str) -> RateLimitDecision:
        """Consume one attempt for ``key`` and return the resulting decision."""
