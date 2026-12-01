"""Route-level rate-limit behavior without weakening inventory invariants."""

import logging

from fastapi.testclient import TestClient

from app.api.rate_limiting import (
    BOOKING_CREATE_POLICY,
    EVENT_SEARCH_POLICY,
    LOGIN_IP_POLICY,
    LOGIN_POLICY,
    REGISTRATION_POLICY,
    RESERVATION_CREATE_POLICY,
)
from app.application.rate_limiting import RateLimitPolicy
from tests.conftest import create_published_event, register_and_login


def set_limit(client: TestClient, policy_name: str, limit: int, window: int = 60) -> None:
    client.app.state.rate_limit_policies[policy_name] = RateLimitPolicy(
        policy_name, limit=limit, window_seconds=window
    )


def assert_limited(response) -> None:
    assert response.status_code == 429, response.text
    assert response.json() == {"code": "HTTP_429", "message": "rate limit exceeded"}
    assert int(response.headers["Retry-After"]) > 0
    assert response.headers["X-Request-ID"]


def test_registration_and_login_have_independent_policies(client: TestClient) -> None:
    set_limit(client, REGISTRATION_POLICY, 1)
    payload = {
        "email": "first@example.com",
        "password": "password123",
        "full_name": "First",
        "role": "USER",
    }
    assert client.post("/api/auth/register", json=payload).status_code == 201
    payload["email"] = "second@example.com"
    assert_limited(client.post("/api/auth/register", json=payload))

    set_limit(client, LOGIN_POLICY, 1)
    credentials = {"email": "unknown@example.com", "password": "wrong-password"}
    assert client.post("/api/auth/login", json=credentials).status_code == 401
    assert_limited(client.post("/api/auth/login", json=credentials))


def test_event_search_ignores_untrusted_proxy_headers_and_operations_are_unaffected(
    client: TestClient,
) -> None:
    set_limit(client, EVENT_SEARCH_POLICY, 1)

    assert client.get("/api/events", headers={"X-Forwarded-For": "198.51.100.1"}).status_code == 200
    assert_limited(client.get("/api/events", headers={"X-Forwarded-For": "198.51.100.2"}))

    for path in ("/health", "/ready", "/metrics", "/app/"):
        assert client.get(path).status_code == 200


def test_default_event_search_policy_rejects_request_61(client: TestClient) -> None:
    policy = client.app.state.rate_limit_policies[EVENT_SEARCH_POLICY]
    assert policy.limit == 60
    assert policy.window_seconds == 60

    for _ in range(60):
        assert client.get("/api/events").status_code == 200
    assert_limited(client.get("/api/events"))


def test_login_ip_policy_blocks_email_rotation(client: TestClient) -> None:
    set_limit(client, LOGIN_IP_POLICY, 2)
    set_limit(client, LOGIN_POLICY, 100)

    for email in ("rotated-1@example.com", "rotated-2@example.com"):
        response = client.post(
            "/api/auth/login", json={"email": email, "password": "wrong-password"}
        )
        assert response.status_code == 401

    assert_limited(
        client.post(
            "/api/auth/login",
            json={"email": "rotated-3@example.com", "password": "wrong-password"},
        )
    )


def test_booking_limit_is_per_verified_user_and_does_not_mutate_inventory(
    client: TestClient,
) -> None:
    organizer = register_and_login(client, "limit-organizer@example.com", role="ORGANIZER")
    first_buyer = register_and_login(client, "limit-buyer-1@example.com")
    second_buyer = register_and_login(client, "limit-buyer-2@example.com")
    event = create_published_event(organizer, total_tickets=4)
    payload = {"event_id": event["id"], "quantity": 1}
    set_limit(client, BOOKING_CREATE_POLICY, 1)

    assert (
        client.post("/api/bookings", headers=first_buyer.headers, json=payload).status_code == 201
    )
    assert_limited(client.post("/api/bookings", headers=first_buyer.headers, json=payload))
    assert (
        client.post("/api/bookings", headers=second_buyer.headers, json=payload).status_code == 201
    )
    assert client.post("/api/bookings", json=payload).status_code == 401

    detail = client.get(f"/api/events/{event['id']}").json()
    assert detail["available_tickets"] == 2


def test_reservation_creation_is_limited_without_touching_other_reservation_actions(
    client: TestClient,
) -> None:
    organizer = register_and_login(client, "hold-organizer@example.com", role="ORGANIZER")
    buyer = register_and_login(client, "hold-buyer@example.com")
    event = create_published_event(organizer, total_tickets=3)
    payload = {"event_id": event["id"], "quantity": 1}
    set_limit(client, RESERVATION_CREATE_POLICY, 1)

    created = client.post("/api/reservations", headers=buyer.headers, json=payload)
    assert created.status_code == 201
    assert_limited(client.post("/api/reservations", headers=buyer.headers, json=payload))

    reservation_id = created.json()["id"]
    assert (
        client.get(f"/api/reservations/{reservation_id}", headers=buyer.headers).status_code == 200
    )
    assert (
        client.delete(f"/api/reservations/{reservation_id}", headers=buyer.headers).status_code
        == 200
    )
    assert client.get(f"/api/events/{event['id']}").json()["available_tickets"] == 3


def test_rejection_logs_and_metrics_do_not_expose_key_material(client: TestClient, caplog) -> None:
    set_limit(client, LOGIN_POLICY, 1)
    email = "sensitive-account@example.com"
    forwarded_ip = "198.51.100.77"
    request = {"email": email, "password": "wrong-password"}

    with caplog.at_level(logging.INFO, logger="eventhub"):
        assert (
            client.post(
                "/api/auth/login", json=request, headers={"X-Forwarded-For": forwarded_ip}
            ).status_code
            == 401
        )
        assert_limited(
            client.post("/api/auth/login", json=request, headers={"X-Forwarded-For": forwarded_ip})
        )

    metrics = client.get("/metrics").text
    assert (
        'eventhub_rate_limit_decisions_total{policy="auth_login",outcome="rejected"} 1' in metrics
    )
    assert (
        'eventhub_rate_limit_decisions_total{policy="auth_login_ip",outcome="allowed"}' in metrics
    )
    for sensitive in (email, forwarded_ip):
        assert sensitive not in caplog.text
        assert sensitive not in metrics
