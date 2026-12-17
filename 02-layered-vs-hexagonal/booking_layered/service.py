"""Middle layer: the business logic, in the typical layered style.

It works, and for a simple CRUD app this style is fine. But look at what the service depends on:

* It **creates its own** database connection and emailer, so it's hard-wired to SQLite and SMTP.
* It reads the clock directly with ``datetime.now``.
* Rules are split across Python (duration, capacity) and SQL (overlaps, in ``data_access.py``).
* Results are plain dicts and errors are ``ValueError`` messages, so callers end up matching
  on the error *text* (see ``api.py``).

Every one of these is a seam that the tests have to monkeypatch (see ``tests/test_layered.py``).
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import UTC, datetime, timedelta

from booking_layered.data_access import BookingDao
from booking_layered.notifications import SmtpEmailer

DB_PATH = "bookings.db"


def _now() -> datetime:
    return datetime.now(UTC)


class BookingService:
    def __init__(self) -> None:
        self.dao = BookingDao(sqlite3.connect(DB_PATH))
        self.emailer = SmtpEmailer()

    def book(self, room_id: str, start: str, end: str, user: str, attendees: int) -> dict:
        start_at, end_at = datetime.fromisoformat(start), datetime.fromisoformat(end)
        if end_at <= start_at:
            raise ValueError("end must be after start")
        if not timedelta(minutes=15) <= end_at - start_at <= timedelta(hours=4):
            raise ValueError("bookings must be between 15 minutes and 4 hours")
        if start_at <= _now():
            raise ValueError("cannot book in the past")

        room = self.dao.get_room(room_id)
        if room is None:
            raise ValueError(f"room {room_id} not found")
        if not 1 <= attendees <= room[2]:
            raise ValueError(f"room holds {room[2]} people")
        if self.dao.find_clashing(room_id, start_at.isoformat(), end_at.isoformat()):
            raise ValueError("room not available at that time")

        booking_id = uuid.uuid4().hex
        self.dao.insert_booking(
            (booking_id, room_id, start_at.isoformat(), end_at.isoformat(), user, attendees)
        )
        self.emailer.send(user, "Booking confirmed", f"{room[1]} booked from {start} to {end}")
        return {"booking_id": booking_id, "room_id": room_id, "start": start, "end": end}

    def cancel(self, booking_id: str, user: str) -> dict:
        row = self.dao.get_booking(booking_id)
        if row is None:
            raise ValueError(f"booking {booking_id} not found")
        if row[4] != user:
            raise ValueError("only the person who booked can cancel")
        if row[6] == "cancelled":
            raise ValueError("booking already cancelled")
        if datetime.fromisoformat(row[2]) <= _now():
            raise ValueError("booking has already started")
        self.dao.set_status(booking_id, "cancelled")
        self.emailer.send(user, "Booking cancelled", f"Booking {booking_id} cancelled")
        return {"booking_id": booking_id, "status": "cancelled"}
