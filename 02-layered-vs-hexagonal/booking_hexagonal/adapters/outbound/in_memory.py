"""In-memory adapters: used by tests and for running locally without any infrastructure.

``InMemoryBookingRepository`` hands out *copies*. That matters: a real database only sees
changes you ``save()``. If the fake returned live objects, a use case that forgot to call
``save()`` would pass every test and then fail in production.
"""

from __future__ import annotations

import copy
from datetime import datetime

from booking_hexagonal.domain.model import Booking, BookingNotFound, Room, RoomNotFound


class InMemoryBookingRepository:
    def __init__(self) -> None:
        self._bookings: dict[str, Booking] = {}

    def add(self, booking: Booking) -> None:
        if booking.booking_id in self._bookings:
            raise ValueError(f"Duplicate booking id {booking.booking_id}")
        self._bookings[booking.booking_id] = copy.deepcopy(booking)

    def get(self, booking_id: str) -> Booking:
        try:
            return copy.deepcopy(self._bookings[booking_id])
        except KeyError:
            raise BookingNotFound(booking_id) from None

    def save(self, booking: Booking) -> None:
        if booking.booking_id not in self._bookings:
            raise BookingNotFound(booking.booking_id)
        self._bookings[booking.booking_id] = copy.deepcopy(booking)

    def in_room_between(self, room_id: str, start: datetime, end: datetime) -> list[Booking]:
        return [
            copy.deepcopy(b)
            for b in self._bookings.values()
            if b.room_id == room_id and b.slot.start < end and b.slot.end > start
        ]


class InMemoryRoomCatalog:
    def __init__(self, rooms: list[Room]) -> None:
        self._rooms = {room.room_id: room for room in rooms}

    def get(self, room_id: str) -> Room:
        try:
            return self._rooms[room_id]
        except KeyError:
            raise RoomNotFound(room_id) from None


class RecordingNotifier:
    """A fake that records what *would* have been sent, so tests can check outcomes."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []  # (kind, booking_id)

    def booking_confirmed(self, booking: Booking, room: Room) -> None:
        self.sent.append(("confirmed", booking.booking_id))

    def booking_cancelled(self, booking: Booking, room: Room) -> None:
        self.sent.append(("cancelled", booking.booking_id))
