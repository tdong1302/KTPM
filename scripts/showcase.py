"""Seed and serve an isolated EventHub showcase on localhost."""

from __future__ import annotations

import argparse
import json
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Event, Thread
from typing import Any

import uvicorn
from fastapi.testclient import TestClient

from app.application.ports import Clock
from app.application.reservation_service import ReservationService
from app.config import Settings
from app.infrastructure.db.base import build_engine, build_session_factory
from app.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from app.workers.reservation_expiry import run as run_reservation_expiry

FIXTURES = Path(__file__).resolve().with_name("showcase_events.json")
VIETNAM_TIME = timezone(timedelta(hours=7))


def request(
    client: TestClient, method: str, path: str, expected_status: int, **kwargs: Any
) -> dict[str, Any]:
    response = client.request(method, path, **kwargs)
    if response.status_code != expected_status:
        raise RuntimeError(
            f"{method} {path} returned {response.status_code}; expected {expected_status}"
        )
    return response.json()


def create_account(client: TestClient, name: str, role: str, email: str) -> dict[str, str]:
    login = {"email": email, "password": token_urlsafe(24)}
    request(
        client, "POST", "/api/auth/register", 201, json={**login, "full_name": name, "role": role}
    )
    session = request(client, "POST", "/api/auth/login", 200, json=login)
    return {"Authorization": f"Bearer {session['access_token']}"}


def seed_events(client: TestClient) -> None:
    fixtures = json.loads(FIXTURES.read_text(encoding="utf-8"))
    organizers = [
        create_account(client, "Minh Nguyễn", "ORGANIZER", "organizer-one@example.com"),
        create_account(client, "Linh Trần", "ORGANIZER", "organizer-two@example.com"),
    ]
    attendee = create_account(client, "An Phạm", "USER", "attendee@example.com")
    today = datetime.now(VIETNAM_TIME).date()
    public_titles = set()
    for index, event in enumerate(fixtures):
        days_ahead = event.pop("days_ahead")
        status = event.pop("status", "PUBLISHED")
        sold = event.pop("confirmed_tickets", 0)
        released = event.pop("released_tickets", 0)
        start = datetime.combine(today + timedelta(days=days_ahead), time(19, 30), VIETNAM_TIME)
        owner = organizers[index % len(organizers)]
        created = request(
            client,
            "POST",
            "/api/events",
            201,
            headers=owner,
            json={
                **event,
                "start_time": start.isoformat(),
                "end_time": (start + timedelta(hours=2)).isoformat(),
            },
        )
        event_id = created["id"]
        path = f"/api/events/{event_id}"
        if status != "DRAFT":
            request(client, "PATCH", path + "/publish", 200, headers=owner)
        if status == "CANCELLED":
            request(client, "PATCH", path + "/cancel", 200, headers=owner)
        if status == "PUBLISHED":
            public_titles.add(event["title"])

        for quantity, confirm in ((sold, True), (released, False)):
            if not quantity:
                continue
            reservation = request(
                client,
                "POST",
                "/api/reservations",
                201,
                headers=attendee,
                json={"event_id": event_id, "quantity": quantity},
            )
            reservation_path = f"/api/reservations/{reservation['id']}"
            if confirm:
                request(client, "POST", reservation_path + "/confirm", 200, headers=attendee)
            else:
                request(client, "DELETE", reservation_path, 200, headers=attendee)

        saved = request(client, "GET", path, 200, headers=owner)
        if saved["status"] != status or saved["available_tickets"] != event["total_tickets"] - sold:
            raise RuntimeError(f"Unexpected showcase state for {event['title']}")

    response = request(client, "GET", "/api/events?size=100", 200)
    if {event["title"] for event in response["items"]} != public_titles:
        raise RuntimeError("The showcase catalogue does not match the published fixture data")
    print(
        f"Loaded {len(fixtures)} showcase events ({len(public_titles)} public).",
        flush=True,
    )


@contextmanager
def expiry_worker(settings: Settings, clock: Clock) -> Iterator[None]:
    # A separate engine avoids sharing the showcase API's SQLite connection.
    engine = build_engine(settings)
    stop = Event()
    service = ReservationService(SqlAlchemyUnitOfWork(build_session_factory(engine)), clock)
    worker = Thread(target=run_reservation_expiry, args=(service, stop), kwargs={"once": False})
    try:
        worker.start()
        try:
            yield
        finally:
            stop.set()
            worker.join()
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8878)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    previous_directory = Path.cwd()
    with TemporaryDirectory(prefix="eventhub-showcase-") as directory:
        database = Path(directory) / "showcase.sqlite3"
        # The app module constructs its default app at import. Keep it away from
        # the repository's .env while creating the explicitly configured showcase.
        os.chdir(directory)
        try:
            from app.main import create_app

            settings = Settings(
                _env_file=None,
                app_name="EventHub Showcase",
                environment="demo",
                database_url=f"sqlite+pysqlite:///{database.as_posix()}",
                db_auto_create=True,
                jwt_secret=token_urlsafe(40),
                bcrypt_rounds=4,
                rate_limit_registration_requests=3,
            )
            previous_log_level = logging.root.manager.disable
            logging.disable(logging.INFO)
            try:
                with TestClient(create_app(settings)) as client:
                    seed_events(client)
            finally:
                logging.disable(previous_log_level)

            print(f"Open http://127.0.0.1:{args.port}/app/ (Ctrl+C to stop).", flush=True)
            application = create_app(settings)
            with expiry_worker(settings, application.state.clock):
                uvicorn.run(application, host="127.0.0.1", port=args.port, proxy_headers=False)
        except KeyboardInterrupt:
            pass
        finally:
            os.chdir(previous_directory)


if __name__ == "__main__":
    main()
