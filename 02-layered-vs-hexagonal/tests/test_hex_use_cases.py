"""Use cases tested through the in-memory adapters. Fast, and no patching anywhere."""

import pytest
from booking_hexagonal.application.use_cases import BookRoomCommand
from booking_hexagonal.domain.model import NotAllowed, RoomNotFound, SlotUnavailable

from .conftest import at


def command(start: int = 10, end: int = 11, room: str = "R1", user: str = "ada"):
    return BookRoomCommand(room, at(start), at(end), user, attendees=3)


def test_booking_is_stored_and_confirmed(app, notifier):
    booking = app.book_room(command())
    assert booking.booking_id == "B1"
    assert notifier.sent == [("confirmed", "B1")]


def test_double_booking_is_rejected_and_nothing_is_sent(app, notifier):
    app.book_room(command(10, 11))
    with pytest.raises(SlotUnavailable):
        app.book_room(command(10, 12, user="bob"))
    assert notifier.sent == [("confirmed", "B1")]


def test_same_time_in_another_room_is_fine(app):
    app.book_room(command(10, 11, room="R1"))
    app.book_room(command(10, 11, room="R2"))


def test_cancelling_frees_the_slot(app, notifier):
    first = app.book_room(command())
    app.cancel_booking(first.booking_id, by="ada")
    second = app.book_room(command(user="bob"))
    assert notifier.sent == [("confirmed", "B1"), ("cancelled", "B1"), ("confirmed", "B2")]
    assert second.booking_id == "B2"


def test_cancel_is_saved(app):
    booking = app.book_room(command())
    app.cancel_booking(booking.booking_id, by="ada")
    # Book the same slot again: only possible if the cancellation was persisted.
    app.book_room(command(user="bob"))


def test_someone_else_cannot_cancel(app):
    booking = app.book_room(command())
    with pytest.raises(NotAllowed):
        app.cancel_booking(booking.booking_id, by="mallory")


def test_unknown_room(app):
    with pytest.raises(RoomNotFound):
        app.book_room(command(room="NOPE"))


def test_time_moves_on(app, clock):
    booking = app.book_room(command(10, 11))
    clock.now = at(10, 30)
    with pytest.raises(Exception, match="started"):
        app.cancel_booking(booking.booking_id, by="ada")
