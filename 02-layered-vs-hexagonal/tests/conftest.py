from datetime import UTC, datetime

import pytest
from booking_hexagonal.adapters.outbound.in_memory import RecordingNotifier
from booking_hexagonal.bootstrap import App, build_app
from booking_hexagonal.domain.model import Room

NOW = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
ROOMS = [Room("R1", "Ada Lovelace room", capacity=6), Room("R2", "Boardroom", capacity=12)]


def at(hour: int, minute: int = 0, day: int = 6) -> datetime:
    return datetime(2026, 1, day, hour, minute, tzinfo=UTC)


class Clock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


class Ids:
    def __init__(self) -> None:
        self.n = 0

    def __call__(self) -> str:
        self.n += 1
        return f"B{self.n}"


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def notifier() -> RecordingNotifier:
    return RecordingNotifier()


@pytest.fixture
def app(clock: Clock, notifier: RecordingNotifier) -> App:
    return build_app(ROOMS, notifier, clock=clock, new_id=Ids())
