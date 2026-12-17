"""The application service: use cases, events between aggregates, concurrency."""

from datetime import date, timedelta

import pytest
from lending.application import CopyReserved, build_lending
from lending.events import HoldReady
from lending.membership_acl import BorrowerProfile
from lending.model import HoldError, Member, RenewalNotAllowed
from lending.repositories import ConcurrencyError, member_repository
from lending.value_objects import CopyId, Isbn, MemberId, Money

DDIA = Isbn("9781449373320")
ADA, BOB, CY = MemberId("ADA"), MemberId("BOB"), MemberId("CY")


class Clock:
    def __init__(self) -> None:
        self.today = date(2026, 3, 2)

    def __call__(self) -> date:
        return self.today

    def advance(self, days: int) -> None:
        self.today += timedelta(days=days)


@pytest.fixture
def world():
    clock, notified, ids = Clock(), [], iter(range(1, 1000))
    service, dispatcher = build_lending(clock, lambda: f"L{next(ids)}", notified.append)
    for member in (ADA, BOB, CY):
        service.register(BorrowerProfile(member, loan_limit=5))
    return service, dispatcher, clock, notified


def test_return_triggers_the_next_hold_via_an_event(world):
    service, dispatcher, clock, notified = world
    service.borrow(ADA, CopyId("C1"), DDIA)
    assert service.place_hold(BOB, DDIA) == 1
    assert service.place_hold(CY, DDIA) == 2

    clock.advance(10)
    assert service.return_copy(ADA, CopyId("C1")) == Money.zero()

    # Member aggregate saved → CopyReturned → HoldQueue aggregate updated → HoldReady.
    assert notified == [HoldReady(BOB, DDIA, CopyId("C1"), clock.today + timedelta(days=7))]
    assert [type(e).__name__ for e in dispatcher.history] == [
        "CopyBorrowed", "HoldPlaced", "HoldPlaced", "CopyReturned", "HoldReady",
    ]


def test_a_reserved_copy_can_only_go_to_the_member_it_is_held_for(world):
    service, _, _, _ = world
    service.borrow(ADA, CopyId("C1"), DDIA)
    service.place_hold(BOB, DDIA)
    service.return_copy(ADA, CopyId("C1"))

    with pytest.raises(CopyReserved):
        service.borrow(CY, CopyId("C1"), DDIA)
    service.borrow(BOB, CopyId("C1"), DDIA)  # BOB collects; the hold is cleared by an event


def test_a_reservation_lapses_after_the_collection_window(world):
    service, _, clock, _ = world
    service.borrow(ADA, CopyId("C1"), DDIA)
    service.place_hold(BOB, DDIA)
    service.return_copy(ADA, CopyId("C1"))
    clock.advance(8)
    service.borrow(CY, CopyId("C1"), DDIA)  # BOB didn't collect in time


def test_holds_block_renewal_across_aggregates(world):
    service, _, _, _ = world
    service.borrow(ADA, CopyId("C1"), DDIA)
    service.renew(ADA, CopyId("C1"))
    service.place_hold(BOB, DDIA)
    with pytest.raises(RenewalNotAllowed, match="waiting"):
        service.renew(ADA, CopyId("C1"))


def test_duplicate_holds_are_rejected(world):
    service, _, _, _ = world
    service.place_hold(BOB, DDIA)
    with pytest.raises(HoldError):
        service.place_hold(BOB, DDIA)


def test_late_return_fine_and_payment(world):
    service, _, clock, _ = world
    service.borrow(ADA, CopyId("C1"), DDIA)
    clock.advance(21 + 5)
    assert service.return_copy(ADA, CopyId("C1")) == Money(100)  # 4 chargeable days × 25p
    service.pay(ADA, Money(100))


def test_optimistic_concurrency_stops_lost_updates():
    repo = member_repository()
    repo.add(Member(ADA))
    first, second = repo.get(ADA), repo.get(ADA)  # two requests load the same member
    first.borrow(CopyId("C1"), DDIA, date(2026, 3, 2), "L1")
    repo.save(first)
    second.borrow(CopyId("C2"), Isbn("9780134685991"), date(2026, 3, 2), "L2")
    with pytest.raises(ConcurrencyError):
        repo.save(second)  # would have silently overwritten the first loan
    assert len(repo.get(ADA).loans) == 1
