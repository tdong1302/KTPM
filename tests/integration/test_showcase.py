import sys
from datetime import UTC, datetime
from time import monotonic, sleep

from fastapi.testclient import TestClient

from app import main
from app.workers import reservation_expiry
from scripts import showcase
from tests.conftest import register_and_login
from tests.unit.fakes import FakeClock


def test_showcase_reclaims_expired_hold(monkeypatch):
    clock = FakeClock(datetime.now(UTC))
    monkeypatch.setattr(main, "SystemClock", lambda: clock)
    monkeypatch.setattr(sys, "argv", ["showcase"])
    monkeypatch.setattr(reservation_expiry, "POLL_SECONDS", 0.05)

    def exercise(app, **_options):
        with TestClient(app) as client:
            buyer = register_and_login(client, "showcase-buyer@example.com")
            other = register_and_login(client, "showcase-other@example.com")
            catalog = client.get("/api/events?size=100").json()
            assert catalog["total"] == 18
            event = next(item for item in catalog["items"] if item["available_tickets"] == 1)
            payload = {"event_id": event["id"], "quantity": 1}
            held = client.post("/api/reservations", headers=buyer.headers, json=payload)
            assert held.status_code == 201
            assert (
                client.post("/api/reservations", headers=other.headers, json=payload).status_code
                == 409
            )

            hold_path = f"/api/reservations/{held.json()['id']}"
            clock.advance(minutes=10)
            deadline = monotonic() + 5
            while monotonic() < deadline:
                status = client.get(hold_path, headers=buyer.headers).json()["status"]
                if status == "EXPIRED":
                    break
                sleep(0.05)
            else:
                raise AssertionError("Showcase worker did not expire the hold")

            assert client.get(f"/api/events/{event['id']}").json()["available_tickets"] == 1
            assert (
                client.post("/api/reservations", headers=other.headers, json=payload).status_code
                == 201
            )

    monkeypatch.setattr(showcase.uvicorn, "run", exercise)
    showcase.main()
