"""The domain: booking rules in plain Python. No database, no HTTP, no email, no clock.

Every rule from the layered version is here, including the overlap rule that the layered
version hid in SQL, and each one can be tested in microseconds.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

MIN_DURATION = timedelta(minutes=15)
MAX_DURATION = timedelta(hours=4)


# --- Errors: one type per kind of failure, so adapters never parse message text ---------


class BookingError(Exception):
    pass


class InvalidSlot(BookingError):
    pass


class CapacityExceeded(BookingError):
    pass


class SlotUnavailable(BookingError):
    pass


class NotAllowed(BookingError):
    pass


class RoomNotFound(BookingError):
    pass


class BookingNotFound(BookingError):
    pass


# --- Value objects and entities ----------------------------------------------------------


@dataclass(frozen=True)
class TimeSlot:
    """A value object: defined only by its values, immutable, and always valid once built."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise InvalidSlot("Times must include a timezone")
        if self.end <= self.start:
            raise InvalidSlot("End must be after start")
        if not MIN_DURATION <= self.end - self.start <= MAX_DURATION:
            raise InvalidSlot("Bookings must be between 15 minutes and 4 hours")

    def overlaps(self, other: TimeSlot) -> bool:
        # Touching slots (10:00–11:00 and 11:00–12:00) do not overlap.
        return self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class Room:
    room_id: str
    name: str
    capacity: int


class BookingStatus(StrEnum):
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


@dataclass
class Booking:
    """An entity: it has an identity (``booking_id``) and its status changes over time."""

    booking_id: str
    room_id: str
    slot: TimeSlot
    booked_by: str
    attendees: int
    status: BookingStatus = BookingStatus.CONFIRMED

    @property
    def is_active(self) -> bool:
        return self.status is BookingStatus.CONFIRMED

    def cancel(self, by: str, now: datetime) -> None:
        if by != self.booked_by:
            raise NotAllowed("Only the person who booked can cancel")
        if not self.is_active:
            raise BookingError("Booking is already cancelled")
        if now >= self.slot.start:
            raise BookingError("Booking has already started")
        self.status = BookingStatus.CANCELLED


def check_can_book(
    room: Room, slot: TimeSlot, attendees: int, existing: Iterable[Booking], now: datetime
) -> None:
    """All the rules for a new booking, in one pure function."""
    if slot.start <= now:
        raise InvalidSlot("Cannot book in the past")
    if not 1 <= attendees <= room.capacity:
        raise CapacityExceeded(f"{room.name} holds 1 to {room.capacity} people")
    for booking in existing:
        if booking.room_id == room.room_id and booking.is_active and booking.slot.overlaps(slot):
            raise SlotUnavailable(f"{room.name} is already booked at that time")
