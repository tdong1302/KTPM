"""HTTP policy, safe key construction and enforcement for API rate limiting."""

from __future__ import annotations

import hashlib
import logging
from ipaddress import ip_address

from fastapi import HTTPException, Request, status

from app.application.rate_limiting import RateLimiter
from app.observability.logging import emit_event

LOGIN_POLICY = "auth_login"
LOGIN_IP_POLICY = "auth_login_ip"
REGISTRATION_POLICY = "auth_registration"
EVENT_SEARCH_POLICY = "public_event_search"
BOOKING_CREATE_POLICY = "booking_create"
RESERVATION_CREATE_POLICY = "reservation_create"

RATE_LIMITED_RESPONSE = {
    429: {
        "description": "Rate limit exceeded",
        "headers": {
            "Retry-After": {
                "description": "Positive seconds until this fixed window resets",
                "schema": {"type": "integer", "minimum": 1},
            }
        },
    }
}

LOGGER = logging.getLogger("eventhub.api.rate_limit")


def validated_client_ip(request: Request) -> str:
    """Use the ASGI peer only; untrusted forwarding headers are deliberately ignored."""
    host = request.client.host if request.client is not None else ""
    try:
        parsed = ip_address(host)
    except ValueError:
        return "unknown"
    if parsed.version == 6 and parsed.ipv4_mapped is not None:
        return parsed.ipv4_mapped.compressed
    return parsed.compressed


def anonymous_key(request: Request) -> str:
    return f"ip:{validated_client_ip(request)}"


def login_key(request: Request, email: str) -> str:
    normalized = email.strip().casefold()
    account_digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"{anonymous_key(request)}:account:{account_digest}"


def actor_event_key(user_id: int, event_id: int) -> str:
    return f"user:{user_id}:event:{event_id}"


def enforce_rate_limit(
    request: Request, limiter: RateLimiter, *, policy_name: str, key: str
) -> None:
    policy = request.app.state.rate_limit_policies[policy_name]
    decision = limiter.check(policy, key)
    outcome = "allowed" if decision.allowed else "rejected"
    request.app.state.metrics.increment(
        "eventhub_rate_limit_decisions_total", (policy.name, outcome)
    )
    if decision.allowed:
        return

    emit_event(
        LOGGER,
        logging.WARNING,
        "rate_limit_rejected",
        log_format=request.app.state.settings.observability_log_format,
        policy=policy.name,
        retry_after_seconds=decision.retry_after_seconds,
    )
    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="rate limit exceeded",
        headers={"Retry-After": str(decision.retry_after_seconds)},
    )
