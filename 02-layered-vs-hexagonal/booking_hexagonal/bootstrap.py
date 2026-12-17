"""Composition root: the one place that knows which adapters plug into which ports.

Swap SQLite for in-memory, or email for a recording fake, here and nowhere else.
"""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from booking_hexagonal.adapters.inbound.http import BookingHttpApi
from booking_hexagonal.adapters.outbound.in_memory import (
    InMemoryBookingRepository,
    InMemoryRoomCatalog,
)
from booking_hexagonal.adapters.outbound.sqlite_repository import SqliteBookingRepository
from booking_hexagonal.application.ports import BookingRepository, Clock, IdGenerator, Notifier
from booking_hexagonal.application.use_cases import BookRoom, CancelBooking
from booking_hexagonal.domain.model import Room


@dataclass
class App:
    book_room: BookRoom
    cancel_booking: CancelBooking
    http: BookingHttpApi


def build_app(
    rooms: list[Room],
    notifier: Notifier,
    *,
    db: sqlite3.Connection | None = None,
    clock: Clock = lambda: datetime.now(UTC),
    new_id: IdGenerator = lambda: uuid.uuid4().hex,
) -> App:
    """``db=None`` gives an in-memory app (tests, demos); pass a connection for SQLite."""
    bookings: BookingRepository = (
        SqliteBookingRepository(db) if db is not None else InMemoryBookingRepository()
    )
    catalog = InMemoryRoomCatalog(rooms)
    book_room = BookRoom(catalog, bookings, notifier, clock, new_id)
    cancel_booking = CancelBooking(catalog, bookings, notifier, clock)
    return App(book_room, cancel_booking, BookingHttpApi(book_room, cancel_booking))
