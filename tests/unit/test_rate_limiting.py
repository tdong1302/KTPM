"""Deterministic tests for the single-process in-memory rate limiter."""

from concurrent.futures import ThreadPoolExecutor

from starlette.requests import Request

from app.api.rate_limiting import LOGIN_IP_POLICY, anonymous_key, login_key, validated_client_ip
from app.application.rate_limiting import RateLimitPolicy
from app.infrastructure.rate_limiting import InMemoryRateLimiter


class FakeClock:
    def __init__(self, value: float = 100.0) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


def test_limit_retry_after_and_window_expiry_are_deterministic() -> None:
    clock = FakeClock()
    limiter = InMemoryRateLimiter(clock)
    policy = RateLimitPolicy("login", limit=2, window_seconds=10)

    assert limiter.check(policy, "account").allowed
    assert limiter.check(policy, "account").allowed
    rejected = limiter.check(policy, "account")
    assert not rejected.allowed
    assert rejected.retry_after_seconds == 10

    clock.advance(9.2)
    assert limiter.check(policy, "account").retry_after_seconds == 1
    clock.advance(0.8)
    assert limiter.check(policy, "account").allowed


def test_different_keys_have_independent_windows() -> None:
    limiter = InMemoryRateLimiter(FakeClock())
    policy = RateLimitPolicy("search", limit=1, window_seconds=60)

    assert limiter.check(policy, "first").allowed
    assert not limiter.check(policy, "first").allowed
    assert limiter.check(policy, "second").allowed


def test_concurrent_checks_never_allow_more_than_the_policy_limit() -> None:
    limiter = InMemoryRateLimiter(FakeClock())
    policy = RateLimitPolicy("reservation", limit=17, window_seconds=60)

    with ThreadPoolExecutor(max_workers=20) as pool:
        decisions = list(pool.map(lambda _: limiter.check(policy, "same-user-event"), range(100)))

    assert sum(decision.allowed for decision in decisions) == 17
    assert all(decision.retry_after_seconds > 0 for decision in decisions if not decision.allowed)


def test_concurrent_login_ip_checks_share_one_limit_despite_rotated_accounts() -> None:
    limiter = InMemoryRateLimiter(FakeClock())
    policy = RateLimitPolicy(LOGIN_IP_POLICY, limit=20, window_seconds=60)

    with ThreadPoolExecutor(max_workers=25) as pool:
        decisions = list(
            pool.map(
                lambda email: limiter.check(policy, "ip:203.0.113.7"),
                (f"rotated-{index}@example.com" for index in range(100)),
            )
        )

    assert sum(decision.allowed for decision in decisions) == 20


def test_state_is_bounded_and_expired_entries_are_removed_first() -> None:
    clock = FakeClock()
    limiter = InMemoryRateLimiter(clock, max_entries=3)
    short = RateLimitPolicy("short", limit=1, window_seconds=1)
    long = RateLimitPolicy("long", limit=1, window_seconds=60)

    for key in ("a", "b", "c"):
        assert limiter.check(short, key).allowed
    assert limiter.entry_count == 3

    clock.advance(2)
    assert limiter.check(long, "d").allowed
    assert limiter.entry_count == 1

    for key in ("e", "f", "g", "h"):
        assert limiter.check(long, key).allowed
        assert limiter.entry_count <= 3


def test_peer_ip_is_validated_and_forwarding_headers_are_ignored() -> None:
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/auth/login",
            "headers": [(b"x-forwarded-for", b"198.51.100.9")],
            "client": ("203.0.113.7", 4567),
        }
    )

    assert validated_client_ip(request) == "203.0.113.7"
    key = login_key(request, " Alice@Example.COM ")
    assert key.startswith("ip:203.0.113.7:account:")
    assert "alice@example.com" not in key
    assert "198.51.100.9" not in key
    assert anonymous_key(request) == "ip:203.0.113.7"


def test_invalid_peer_address_uses_one_bounded_fallback_key() -> None:
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/events",
            "headers": [],
            "client": ("not-an-ip", 1234),
        }
    )

    assert validated_client_ip(request) == "unknown"
