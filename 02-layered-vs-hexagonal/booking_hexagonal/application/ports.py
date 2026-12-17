"""Ports: the interfaces the application needs from the outside world.

The application *owns* these. Adapters (SQLite, in-memory, email) implement them, so every
dependency arrow points inward: adapters import this file, and this file imports nothing
from adapters.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from booking_hexagonal.domain.model import Booking, Room


class BookingRepository(Protocol):
    def add(self, booking: Booking) -> None: ...

    def get(self, booking_id: str) -> Booking:
        """Raises BookingNotFound."""
        ...

    def save(self, booking: Booking) -> None: ...

    def in_room_between(self, room_id: str, start: datetime, end: datetime) -> list[Booking]:
        """Bookings in the room that *might* clash. The domain makes the final decision."""
        ...


class RoomCatalog(Protocol):
    def get(self, room_id: str) -> Room:
        """Raises RoomNotFound."""
        ...


class Notifier(Protocol):
    def booking_confirmed(self, booking: Booking, room: Room) -> None: ...

    def booking_cancelled(self, booking: Booking, room: Room) -> None: ...


type Clock = Callable[[], datetime]
type IdGenerator = Callable[[], str]
