"""SQLite adapter for the BookingRepository port.

Its only job is translating between rows and domain objects. Booking rules stay in the
domain: the SQL query below is just a cheap pre-filter, and ``check_can_book`` decides.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from booking_hexagonal.domain.model import Booking, BookingNotFound, BookingStatus, TimeSlot

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    booking_id TEXT PRIMARY KEY,
    room_id    TEXT NOT NULL,
    start_at   TEXT NOT NULL,
    end_at     TEXT NOT NULL,
    booked_by  TEXT NOT NULL,
    attendees  INTEGER NOT NULL,
    status     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS bookings_room_time ON bookings (room_id, start_at);
"""

_COLUMNS = "booking_id, room_id, start_at, end_at, booked_by, attendees, status"


class SqliteBookingRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._conn.executescript(SCHEMA)

    def add(self, booking: Booking) -> None:
        with self._conn:
            self._conn.execute(
                f"INSERT INTO bookings ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                self._to_row(booking),
            )

    def get(self, booking_id: str) -> Booking:
        row = self._conn.execute(
            f"SELECT {_COLUMNS} FROM bookings WHERE booking_id = ?", (booking_id,)
        ).fetchone()
        if row is None:
            raise BookingNotFound(booking_id)
        return self._from_row(row)

    def save(self, booking: Booking) -> None:
        with self._conn:
            updated = self._conn.execute(
                "UPDATE bookings SET status = ?, attendees = ? WHERE booking_id = ?",
                (booking.status.value, booking.attendees, booking.booking_id),
            ).rowcount
        if updated == 0:
            raise BookingNotFound(booking.booking_id)

    def in_room_between(self, room_id: str, start: datetime, end: datetime) -> list[Booking]:
        rows = self._conn.execute(
            f"SELECT {_COLUMNS} FROM bookings WHERE room_id = ? AND start_at < ? AND end_at > ?",
            (room_id, _iso(end), _iso(start)),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    @staticmethod
    def _to_row(b: Booking) -> tuple:
        return (b.booking_id, b.room_id, _iso(b.slot.start), _iso(b.slot.end),
                b.booked_by, b.attendees, b.status.value)

    @staticmethod
    def _from_row(row: tuple) -> Booking:
        booking_id, room_id, start_at, end_at, booked_by, attendees, status = row
        return Booking(
            booking_id=booking_id,
            room_id=room_id,
            slot=TimeSlot(datetime.fromisoformat(start_at), datetime.fromisoformat(end_at)),
            booked_by=booked_by,
            attendees=attendees,
            status=BookingStatus(status),
        )


def _iso(moment: datetime) -> str:
    # Store everything in UTC so string comparison in SQL matches time order.
    return moment.astimezone(UTC).isoformat()
