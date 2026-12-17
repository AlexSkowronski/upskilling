"""Use cases (the inbound ports): what the application can *do*.

Each use case loads what it needs through ports, asks the domain to decide, then saves and
notifies. It doesn't know whether it's being called from HTTP, a CLI or a test, or whether
storage is SQLite or a dict.

One limitation worth knowing: between ``in_room_between`` and ``add``, another request
could book the same slot (a race condition). In production you'd back the domain rule with
a database constraint (e.g. a Postgres exclusion constraint), and treat that constraint
error as ``SlotUnavailable`` in the repository adapter.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from booking_hexagonal.application.ports import (
    BookingRepository,
    Clock,
    IdGenerator,
    Notifier,
    RoomCatalog,
)
from booking_hexagonal.domain.model import Booking, TimeSlot, check_can_book


@dataclass(frozen=True)
class BookRoomCommand:
    room_id: str
    start: datetime
    end: datetime
    booked_by: str
    attendees: int


class BookRoom:
    def __init__(
        self,
        rooms: RoomCatalog,
        bookings: BookingRepository,
        notifier: Notifier,
        clock: Clock,
        new_id: IdGenerator,
    ) -> None:
        self._rooms = rooms
        self._bookings = bookings
        self._notifier = notifier
        self._clock = clock
        self._new_id = new_id

    def __call__(self, command: BookRoomCommand) -> Booking:
        room = self._rooms.get(command.room_id)
        slot = TimeSlot(command.start, command.end)
        existing = self._bookings.in_room_between(room.room_id, slot.start, slot.end)
        check_can_book(room, slot, command.attendees, existing, now=self._clock())

        booking = Booking(
            booking_id=self._new_id(),
            room_id=room.room_id,
            slot=slot,
            booked_by=command.booked_by,
            attendees=command.attendees,
        )
        self._bookings.add(booking)
        self._notifier.booking_confirmed(booking, room)
        return booking


class CancelBooking:
    def __init__(
        self, rooms: RoomCatalog, bookings: BookingRepository, notifier: Notifier, clock: Clock
    ) -> None:
        self._rooms = rooms
        self._bookings = bookings
        self._notifier = notifier
        self._clock = clock

    def __call__(self, booking_id: str, by: str) -> Booking:
        booking = self._bookings.get(booking_id)
        booking.cancel(by=by, now=self._clock())
        self._bookings.save(booking)
        self._notifier.booking_cancelled(booking, self._rooms.get(booking.room_id))
        return booking
