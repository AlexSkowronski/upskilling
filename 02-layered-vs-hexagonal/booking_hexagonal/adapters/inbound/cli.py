"""CLI adapter (driving side): a second way into the *same* use cases.

Adding this took no changes to the domain or the use cases. That's the payoff of ports and
adapters: a new entry point (CLI, queue consumer, scheduled job) is just a new adapter.

    python -m booking_hexagonal.adapters.inbound.cli book --room R1 --user ada \\
        --start 2026-01-06T10:00+00:00 --end 2026-01-06T11:00+00:00 --attendees 4
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from datetime import datetime
from typing import TextIO

from booking_hexagonal.application.use_cases import BookRoom, BookRoomCommand, CancelBooking
from booking_hexagonal.domain.model import BookingError


def run(
    argv: Sequence[str], book_room: BookRoom, cancel_booking: CancelBooking, out: TextIO
) -> int:
    parser = argparse.ArgumentParser(prog="rooms")
    commands = parser.add_subparsers(dest="command", required=True)

    book = commands.add_parser("book")
    book.add_argument("--room", required=True)
    book.add_argument("--user", required=True)
    book.add_argument("--start", required=True, type=datetime.fromisoformat)
    book.add_argument("--end", required=True, type=datetime.fromisoformat)
    book.add_argument("--attendees", required=True, type=int)

    cancel = commands.add_parser("cancel")
    cancel.add_argument("booking_id")
    cancel.add_argument("--user", required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "book":
            booking = book_room(
                BookRoomCommand(args.room, args.start, args.end, args.user, args.attendees)
            )
            print(f"Booked {booking.booking_id}", file=out)
        else:
            cancel_booking(args.booking_id, by=args.user)
            print(f"Cancelled {args.booking_id}", file=out)
    except BookingError as exc:
        print(f"Error: {exc}", file=out)
        return 1
    return 0
