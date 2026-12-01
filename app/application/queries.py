"""CQRS-lite read orchestration and transport-neutral read models.

Queries reuse the existing repositories and PostgreSQL database, but stay separate from
command services so reads cannot accidentally commit or participate in inventory mutation.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.application.ports import EventQuery, QueryContext
from app.domain.enums import BookingStatus, EventStatus, ReservationStatus, UserRole
from app.domain.errors import ForbiddenError, NotFoundError
from app.domain.models import Booking, Event, Page
from app.domain.reservation import Reservation

MAX_PAGE_SIZE = 100
SORTABLE_EVENT_FIELDS = frozenset({"start_time", "price", "created_at"})


@dataclass(frozen=True)
class EventView:
    id: int
    title: str
    description: str
    category: str
    city: str
    location: str
    start_time: datetime
    end_time: datetime
    total_tickets: int
    available_tickets: int
    price: Decimal
    status: EventStatus
    organizer_id: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class BookingView:
    id: int
    user_id: int
    event_id: int
    event_title: str
    event_start_time: datetime | None
    quantity: int
    unit_price: Decimal
    total_price: Decimal
    status: BookingStatus
    created_at: datetime
    cancelled_at: datetime | None


@dataclass(frozen=True)
class ReservationView:
    id: int
    event_id: int
    quantity: int
    status: ReservationStatus
    expires_at: datetime
    booking_id: int | None


def normalise_paging(page: int, size: int) -> tuple[int, int]:
    return max(1, page), min(max(1, size), MAX_PAGE_SIZE)


def _event_view(event: Event) -> EventView:
    return EventView(
        id=event.id,
        title=event.title,
        description=event.description,
        category=event.category,
        city=event.city,
        location=event.location,
        start_time=event.start_time,
        end_time=event.end_time,
        total_tickets=event.total_tickets,
        available_tickets=event.available_tickets,
        price=event.price,
        status=event.status,
        organizer_id=event.organizer_id,
        created_at=event.created_at,
        updated_at=event.updated_at,
    )


def _booking_view(booking: Booking) -> BookingView:
    return BookingView(
        id=booking.id,
        user_id=booking.user_id,
        event_id=booking.event_id,
        event_title=booking.event_title,
        event_start_time=booking.event_start_time,
        quantity=booking.quantity,
        unit_price=booking.unit_price,
        total_price=booking.total_price,
        status=booking.status,
        created_at=booking.created_at,
        cancelled_at=booking.cancelled_at,
    )


def _reservation_view(reservation: Reservation) -> ReservationView:
    return ReservationView(
        id=reservation.id,
        event_id=reservation.event_id,
        quantity=reservation.quantity,
        status=reservation.status,
        expires_at=reservation.expires_at,
        booking_id=reservation.booking_id,
    )


class EventQueryService:
    def __init__(self, context: QueryContext) -> None:
        self._context = context

    def search_public(self, query: EventQuery, page: int, size: int) -> Page[EventView]:
        page, size = normalise_paging(page, size)
        sort_by = query.sort_by if query.sort_by in SORTABLE_EVENT_FIELDS else "start_time"
        effective = EventQuery(
            q=query.q,
            city=query.city,
            category=query.category,
            status=EventStatus.PUBLISHED,
            organizer_id=query.organizer_id,
            only_upcoming=True,
            sort_by=sort_by,
            sort_desc=query.sort_desc,
        )
        with self._context as context:
            items, total = context.events.search(effective, page, size)
        return Page(items=[_event_view(item) for item in items], total=total, page=page, size=size)

    def list_mine(
        self,
        actor_id: int,
        actor_role: UserRole,
        page: int,
        size: int,
        event_status: EventStatus | None = None,
    ) -> Page[EventView]:
        if not actor_role.can_organize:
            raise ForbiddenError("only ORGANIZER or ADMIN can list owned events")
        page, size = normalise_paging(page, size)
        query = EventQuery(
            status=event_status,
            organizer_id=actor_id,
            sort_by="created_at",
            sort_desc=True,
        )
        with self._context as context:
            items, total = context.events.search(query, page, size)
        return Page(items=[_event_view(item) for item in items], total=total, page=page, size=size)

    def get(
        self, event_id: int, actor_id: int | None = None, actor_role: UserRole | None = None
    ) -> EventView:
        with self._context as context:
            event = context.events.get_by_id(event_id)
        if event is None or not event.is_visible_to(actor_id, actor_role):
            raise NotFoundError("event not found")
        return _event_view(event)


class BookingQueryService:
    def __init__(self, context: QueryContext) -> None:
        self._context = context

    def list_mine(self, actor_id: int, page: int, size: int) -> Page[BookingView]:
        page, size = normalise_paging(page, size)
        with self._context as context:
            items, total = context.bookings.list_by_user(actor_id, page, size)
        return Page(
            items=[_booking_view(item) for item in items], total=total, page=page, size=size
        )

    def get(self, booking_id: int, actor_id: int, actor_role: UserRole) -> BookingView:
        with self._context as context:
            booking = context.bookings.get_by_id(booking_id)
        if booking is None:
            raise NotFoundError("booking not found")
        if not booking.is_owned_by(actor_id, actor_role):
            raise ForbiddenError("this booking belongs to another user")
        return _booking_view(booking)


class ReservationQueryService:
    def __init__(self, context: QueryContext) -> None:
        self._context = context

    def get(self, reservation_id: int, actor_id: int) -> ReservationView:
        with self._context as context:
            reservation = context.reservations.get_by_id(reservation_id)
        if reservation is None:
            raise NotFoundError("reservation not found")
        if reservation.user_id != actor_id:
            raise ForbiddenError("this reservation belongs to another user")
        return _reservation_view(reservation)
