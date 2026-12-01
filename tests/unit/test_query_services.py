"""CQRS-lite query orchestration without HTTP or a database."""

from datetime import timedelta
from decimal import Decimal

import pytest

from app.application.booking_service import BookingService
from app.application.event_service import EventService
from app.application.ports import EventQuery
from app.application.queries import (
    BookingQueryService,
    BookingView,
    EventQueryService,
    EventView,
    ReservationQueryService,
    ReservationView,
)
from app.application.reservation_service import ReservationService
from app.domain.enums import EventStatus, UserRole
from app.domain.errors import ForbiddenError, NotFoundError
from app.domain.models import Booking
from app.domain.reservation import Reservation
from tests.unit.fakes import FakeClock, FakeUnitOfWork, make_event

ORGANIZER_ID = 1
OTHER_ORGANIZER_ID = 2
BUYER_ID = 10
OTHER_BUYER_ID = 11


def test_command_services_do_not_expose_http_read_use_cases() -> None:
    assert not hasattr(EventService, "search_public")
    assert not hasattr(EventService, "list_mine")
    assert not hasattr(EventService, "get")
    assert not hasattr(BookingService, "list_mine")
    assert not hasattr(BookingService, "get")
    assert not hasattr(ReservationService, "get")


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


def add_booking(
    uow: FakeUnitOfWork, *, user_id: int, created_offset: int = 0, quantity: int = 1
) -> Booking:
    clock = FakeClock()
    return uow.bookings.add(
        Booking(
            user_id=user_id,
            event_id=1,
            event_title="Concert",
            event_start_time=clock.now() + timedelta(days=30),
            quantity=quantity,
            unit_price=Decimal("50.00"),
            created_at=clock.now() + timedelta(minutes=created_offset),
        )
    )


class TestEventQueries:
    def test_public_search_owns_filter_paging_sort_and_read_mapping(self, uow: FakeUnitOfWork):
        make_event(uow, ORGANIZER_ID, status=EventStatus.DRAFT)
        published = make_event(uow, ORGANIZER_ID, status=EventStatus.PUBLISHED)
        service = EventQueryService(uow)

        result = service.search_public(
            EventQuery(city="Hanoi", sort_by="password_hash"), page=0, size=5000
        )

        effective, page, size = uow.events.search_calls[-1]
        assert (page, size) == (1, 100)
        assert effective.status == EventStatus.PUBLISHED
        assert effective.only_upcoming is True
        assert effective.sort_by == "start_time"
        assert result.total == 1
        assert [item.id for item in result.items] == [published.id]
        assert isinstance(result.items[0], EventView)
        assert uow.commits == 0

    def test_organizer_dashboard_filters_owner_status_and_orders_newest_first(
        self, uow: FakeUnitOfWork
    ):
        owned = make_event(uow, ORGANIZER_ID, status=EventStatus.DRAFT)
        make_event(uow, ORGANIZER_ID, status=EventStatus.PUBLISHED)
        make_event(uow, OTHER_ORGANIZER_ID, status=EventStatus.DRAFT)
        service = EventQueryService(uow)

        result = service.list_mine(
            ORGANIZER_ID,
            UserRole.ORGANIZER,
            page=1,
            size=20,
            event_status=EventStatus.DRAFT,
        )

        effective, page, size = uow.events.search_calls[-1]
        assert (page, size) == (1, 20)
        assert effective.organizer_id == ORGANIZER_ID
        assert effective.status == EventStatus.DRAFT
        assert (effective.sort_by, effective.sort_desc) == ("created_at", True)
        assert [item.id for item in result.items] == [owned.id]
        assert uow.commits == 0

    def test_organizer_dashboard_rejects_plain_user(self, uow: FakeUnitOfWork):
        with pytest.raises(ForbiddenError):
            EventQueryService(uow).list_mine(ORGANIZER_ID, UserRole.USER, page=1, size=20)

    def test_event_detail_preserves_visibility_rules(self, uow: FakeUnitOfWork):
        draft = make_event(uow, ORGANIZER_ID, status=EventStatus.DRAFT)
        service = EventQueryService(uow)

        with pytest.raises(NotFoundError):
            service.get(draft.id, OTHER_ORGANIZER_ID, UserRole.USER)
        assert service.get(draft.id, ORGANIZER_ID, UserRole.ORGANIZER).id == draft.id
        assert service.get(draft.id, 999, UserRole.ADMIN).id == draft.id


class TestBookingQueries:
    def test_history_is_owned_paginated_newest_first_and_mapped(self, uow: FakeUnitOfWork):
        older = add_booking(uow, user_id=BUYER_ID, created_offset=1)
        newer = add_booking(uow, user_id=BUYER_ID, created_offset=2, quantity=2)
        add_booking(uow, user_id=OTHER_BUYER_ID, created_offset=3)
        service = BookingQueryService(uow)

        result = service.list_mine(BUYER_ID, page=1, size=1)

        assert (result.total, result.total_pages) == (2, 2)
        assert [item.id for item in result.items] == [newer.id]
        assert result.items[0].total_price == Decimal("100.00")
        assert isinstance(result.items[0], BookingView)
        assert older.id != newer.id
        assert uow.commits == 0

    def test_booking_detail_preserves_owner_and_admin_rules(self, uow: FakeUnitOfWork):
        booking = add_booking(uow, user_id=BUYER_ID)
        service = BookingQueryService(uow)

        assert service.get(booking.id, BUYER_ID, UserRole.USER).id == booking.id
        assert service.get(booking.id, 999, UserRole.ADMIN).id == booking.id
        with pytest.raises(ForbiddenError):
            service.get(booking.id, OTHER_BUYER_ID, UserRole.USER)
        with pytest.raises(NotFoundError):
            service.get(9999, BUYER_ID, UserRole.USER)


class TestReservationQueries:
    def test_reservation_detail_preserves_ownership_and_mapping(self, uow: FakeUnitOfWork):
        clock = FakeClock()
        reservation = uow.reservations.add(
            Reservation(
                user_id=BUYER_ID,
                event_id=1,
                quantity=2,
                created_at=clock.now(),
                expires_at=clock.now() + timedelta(minutes=10),
            )
        )
        service = ReservationQueryService(uow)

        result = service.get(reservation.id, BUYER_ID)

        assert isinstance(result, ReservationView)
        assert (result.id, result.event_id, result.quantity) == (reservation.id, 1, 2)
        assert uow.commits == 0
        with pytest.raises(ForbiddenError):
            service.get(reservation.id, OTHER_BUYER_ID)
        with pytest.raises(NotFoundError):
            service.get(9999, BUYER_ID)
