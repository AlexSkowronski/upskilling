"""Email adapter for the Notifier port.

The actual sending is injected as a function. In production you'd pass
``smtplib.SMTP(host).send_message``; in tests, ``list.append``. So the message-building logic
is testable without patching ``smtplib``, unlike the layered version.
"""

from __future__ import annotations

from collections.abc import Callable
from email.message import EmailMessage

from booking_hexagonal.domain.model import Booking, Room


class EmailNotifier:
    def __init__(
        self,
        send: Callable[[EmailMessage], object],
        sender: str = "rooms@example.com",
        address_for: Callable[[str], str] = lambda user: user,
    ) -> None:
        self._send = send
        self._sender = sender
        self._address_for = address_for

    def booking_confirmed(self, booking: Booking, room: Room) -> None:
        when = f"{booking.slot.start:%a %d %b, %H:%M}–{booking.slot.end:%H:%M} UTC"
        self._email(booking.booked_by, f"Booked: {room.name}", f"{room.name} is yours, {when}.")

    def booking_cancelled(self, booking: Booking, room: Room) -> None:
        self._email(
            booking.booked_by, f"Cancelled: {room.name}", f"Booking {booking.booking_id} cancelled."
        )

    def _email(self, user: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self._sender
        message["To"] = self._address_for(user)
        message["Subject"] = subject
        message.set_content(body)
        self._send(message)
