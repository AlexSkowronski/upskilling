"""Bottom layer: talks to SQLite directly and returns raw rows.

Notice the overlap rule (``start < ? AND end > ?``) lives in SQL here. That's a business rule
hidden in the data layer: to read the full booking rules you have to read SQL, and to test
them you need a database.
"""

from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
    room_id  TEXT PRIMARY KEY,
    name     TEXT NOT NULL,
    capacity INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS bookings (
    booking_id TEXT PRIMARY KEY,
    room_id    TEXT NOT NULL REFERENCES rooms(room_id),
    start_at   TEXT NOT NULL,
    end_at     TEXT NOT NULL,
    booked_by  TEXT NOT NULL,
    attendees  INTEGER NOT NULL,
    status     TEXT NOT NULL DEFAULT 'confirmed'
);
"""


class BookingDao:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.executescript(SCHEMA)

    def add_room(self, room_id: str, name: str, capacity: int) -> None:
        self.conn.execute("INSERT INTO rooms VALUES (?, ?, ?)", (room_id, name, capacity))
        self.conn.commit()

    def get_room(self, room_id: str) -> tuple[str, str, int] | None:
        return self.conn.execute(
            "SELECT room_id, name, capacity FROM rooms WHERE room_id = ?", (room_id,)
        ).fetchone()

    def find_clashing(self, room_id: str, start_iso: str, end_iso: str) -> list[tuple]:
        return self.conn.execute(
            "SELECT booking_id FROM bookings "
            "WHERE room_id = ? AND status = 'confirmed' AND start_at < ? AND end_at > ?",
            (room_id, end_iso, start_iso),
        ).fetchall()

    def insert_booking(self, row: tuple) -> None:
        self.conn.execute("INSERT INTO bookings VALUES (?, ?, ?, ?, ?, ?, 'confirmed')", row)
        self.conn.commit()

    def get_booking(self, booking_id: str) -> tuple | None:
        return self.conn.execute(
            "SELECT * FROM bookings WHERE booking_id = ?", (booking_id,)
        ).fetchone()

    def set_status(self, booking_id: str, status: str) -> None:
        self.conn.execute(
            "UPDATE bookings SET status = ? WHERE booking_id = ?", (status, booking_id)
        )
        self.conn.commit()
