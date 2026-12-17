"""A contract test: the SAME tests run against every BookingRepository adapter.

This is how you trust the in-memory fake in the use case tests: it's proven to behave
like the real SQLite adapter. Add a Postgres adapter later? Add it to ``params`` below.
"""

import sqlite3
from datetime import timedelta, timezone

import pytest
from booking_hexagonal.adapters.outbound.in_memory import InMemoryBookingRepository
from booking_hexagonal.adapters.outbound.sqlite_repository import SqliteBookingRepository
from booking_hexagonal.domain.model import (
    Booking,
    BookingNotFound,
    BookingStatus,
    TimeSlot,
)

from .conftest import NOW, at


@pytest.fixture(params=["in_memory", "sqlite"])
def repo(request):
    if request.param == "in_memory":
        return InMemoryBookingRepository()
    return SqliteBookingRepository(sqlite3.connect(":memory:"))


def make(booking_id: str = "B1", room: str = "R1", start: int = 10, end: int = 11) -> Booking:
    return Booking(booking_id, room, TimeSlot(at(start), at(end)), "ada", 3)


def test_round_trip(repo):
    original = make()
    repo.add(original)
    assert repo.get("B1") == original


def test_missing_booking(repo):
    with pytest.raises(BookingNotFound):
        repo.get("nope")


def test_changes_are_only_kept_after_save(repo):
    repo.add(make())
    loaded = repo.get("B1")
    loaded.cancel(by="ada", now=NOW)
    assert repo.get("B1").status is BookingStatus.CONFIRMED  # not saved yet
    repo.save(loaded)
    assert repo.get("B1").status is BookingStatus.CANCELLED


def test_in_room_between_filters_by_room_and_time(repo):
    repo.add(make("B1", "R1", 9, 10))
    repo.add(make("B2", "R1", 10, 11))
    repo.add(make("B3", "R1", 12, 13))
    repo.add(make("B4", "R2", 10, 11))
    found = repo.in_room_between("R1", at(10, 30), at(12))
    assert [b.booking_id for b in found] == ["B2"]


def test_timezones_are_compared_correctly(repo):
    # 10:00–11:00 UTC, searched for as 11:30–12:30 in UTC+1 (= 10:30–11:30 UTC): a clash.
    repo.add(make("B1", "R1", 10, 11))
    paris = timezone(timedelta(hours=1))
    start = at(10, 30).astimezone(paris)
    assert start.hour == 11
    found = repo.in_room_between("R1", start, start + timedelta(hours=1))
    assert [b.booking_id for b in found] == ["B1"]
