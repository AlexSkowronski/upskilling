"""HTTP adapter (driving side): JSON in, use case call, JSON out.

Framework-free so it stays readable. With FastAPI or Flask, these functions would be the
route handlers. The rest of the app wouldn't change at all.

Errors map to status codes by **exception type**, using a table, never by message text.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from booking_hexagonal.application.use_cases import BookRoom, BookRoomCommand, CancelBooking
from booking_hexagonal.domain.model import (
    Booking,
    BookingError,
    BookingNotFound,
    CapacityExceeded,
    InvalidSlot,
    NotAllowed,
    RoomNotFound,
    SlotUnavailable,
)

type Response = tuple[int, dict[str, Any]]

# Most specific first. Anything else that is a BookingError is a generic 409 conflict.
STATUS_FOR_ERROR: dict[type[BookingError], int] = {
    RoomNotFound: 404,
    BookingNotFound: 404,
    NotAllowed: 403,
    SlotUnavailable: 409,
    InvalidSlot: 422,
    CapacityExceeded: 422,
    BookingError: 409,
}


def _status_for(error: BookingError) -> int:
    for cls in type(error).__mro__:
        if cls in STATUS_FOR_ERROR:
            return STATUS_FOR_ERROR[cls]
    return 500


def _serialise(booking: Booking) -> dict[str, Any]:
    return {
        "booking_id": booking.booking_id,
        "room_id": booking.room_id,
        "start": booking.slot.start.isoformat(),
        "end": booking.slot.end.isoformat(),
        "booked_by": booking.booked_by,
        "attendees": booking.attendees,
        "status": booking.status.value,
    }


class BookingHttpApi:
    def __init__(self, book_room: BookRoom, cancel_booking: CancelBooking) -> None:
        self._book_room = book_room
        self._cancel_booking = cancel_booking

    def post_booking(self, body: Mapping[str, Any], user: str) -> Response:
        try:
            command = BookRoomCommand(
                room_id=str(body["room_id"]),
                start=datetime.fromisoformat(body["start"]),
                end=datetime.fromisoformat(body["end"]),
                booked_by=user,
                attendees=int(body["attendees"]),
            )
        except KeyError as exc:
            return 400, {"error": f"Missing field {exc.args[0]!r}"}
        except (TypeError, ValueError) as exc:
            return 400, {"error": f"Invalid request: {exc}"}

        try:
            booking = self._book_room(command)
        except BookingError as exc:
            return _status_for(exc), {"error": str(exc), "type": type(exc).__name__}
        return 201, _serialise(booking)

    def delete_booking(self, booking_id: str, user: str) -> Response:
        try:
            booking = self._cancel_booking(booking_id, by=user)
        except BookingError as exc:
            return _status_for(exc), {"error": str(exc), "type": type(exc).__name__}
        return 200, _serialise(booking)
