"""Pure domain tests: no database, no fakes, no patching. Just objects and rules."""

from datetime import datetime, timedelta

import pytest
from booking_hexagonal.domain.model import (
    Booking,
    BookingError,
    CapacityExceeded,
    InvalidSlot,
    NotAllowed,
    Room,
    SlotUnavailable,
    TimeSlot,
    check_can_book,
)

from .conftest import NOW, at

ROOM = Room("R1", "Ada", capacity=4)


def booking(start: int, end: int, *, cancelled: bool = False, by: str = "ada") -> Booking:
    b = Booking("B1", "R1", TimeSlot(at(start), at(end)), by, 2)
    if cancelled:
        b.cancel(by=by, now=NOW)
    return b


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (at(10), at(10)),  # zero length
        (at(11), at(10)),  # backwards
        (at(10), at(10, 10)),  # under 15 minutes
        (at(9), at(13, 30)),  # over 4 hours
        (datetime(2026, 1, 6, 10), datetime(2026, 1, 6, 11)),  # no timezone
    ],
)
def test_invalid_slots_cannot_exist(start, end):
    with pytest.raises(InvalidSlot):
        TimeSlot(start, end)


def test_touching_slots_do_not_overlap():
    assert not TimeSlot(at(10), at(11)).overlaps(TimeSlot(at(11), at(12)))
    assert TimeSlot(at(10), at(11)).overlaps(TimeSlot(at(10, 45), at(12)))


def test_can_book_a_free_slot():
    check_can_book(ROOM, TimeSlot(at(10), at(11)), 4, [booking(11, 12)], NOW)


def test_clash_with_an_active_booking():
    with pytest.raises(SlotUnavailable):
        check_can_book(ROOM, TimeSlot(at(10), at(11)), 2, [booking(10, 12)], NOW)


def test_cancelled_bookings_free_the_slot():
    check_can_book(ROOM, TimeSlot(at(10), at(11)), 2, [booking(10, 12, cancelled=True)], NOW)


@pytest.mark.parametrize("attendees", [0, 5])
def test_capacity(attendees):
    with pytest.raises(CapacityExceeded):
        check_can_book(ROOM, TimeSlot(at(10), at(11)), attendees, [], NOW)


def test_cannot_book_in_the_past():
    past = TimeSlot(NOW - timedelta(hours=1), NOW)
    with pytest.raises(InvalidSlot):
        check_can_book(ROOM, past, 2, [], NOW)


def test_only_the_booker_can_cancel_and_only_before_it_starts():
    b = booking(10, 11)
    with pytest.raises(NotAllowed):
        b.cancel(by="bob", now=NOW)
    with pytest.raises(BookingError, match="started"):
        b.cancel(by="ada", now=at(10))
    b.cancel(by="ada", now=NOW)
    assert not b.is_active
    with pytest.raises(BookingError, match="already cancelled"):
        b.cancel(by="ada", now=NOW)
