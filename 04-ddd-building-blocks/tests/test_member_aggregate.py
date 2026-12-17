"""The Member aggregate tested directly: pure objects, no repositories or services."""

from datetime import date, timedelta

import pytest
from lending.events import CopyBorrowed, CopyReturned, FinePaid, LoanRenewed
from lending.model import (
    AlreadyBorrowingTitle,
    HasOverdueLoans,
    Loan,
    LoanLimitReached,
    Member,
    NoSuchLoan,
    OutstandingFines,
    RenewalNotAllowed,
)
from lending.policies import FinePolicy
from lending.value_objects import CopyId, Isbn, MemberId, Money

TODAY = date(2026, 3, 2)
BOOKS = [Isbn(i) for i in ("9780134685991", "9781617294549", "9780321125217",
                           "9781492056355", "9780596007126", "9781449373320")]


def member(limit: int = 5) -> Member:
    return Member(MemberId("M1"), loan_limit=limit)


def test_borrowing_records_a_loan_and_an_event():
    m = member()
    loan = m.borrow(CopyId("C1"), BOOKS[0], TODAY, loan_id="L1")
    assert loan.due_on == TODAY + timedelta(days=21)
    assert m.pull_events() == [CopyBorrowed(MemberId("M1"), CopyId("C1"), BOOKS[0], loan.due_on)]
    assert m.pull_events() == []  # pulled once


def test_loan_limit():
    m = member(limit=2)
    m.borrow(CopyId("C1"), BOOKS[0], TODAY, "L1")
    m.borrow(CopyId("C2"), BOOKS[1], TODAY, "L2")
    with pytest.raises(LoanLimitReached):
        m.borrow(CopyId("C3"), BOOKS[2], TODAY, "L3")


def test_cannot_borrow_two_copies_of_the_same_title():
    m = member()
    m.borrow(CopyId("C1"), BOOKS[0], TODAY, "L1")
    with pytest.raises(AlreadyBorrowingTitle):
        m.borrow(CopyId("C9"), BOOKS[0], TODAY, "L2")


def test_overdue_loans_block_borrowing():
    m = member()
    m.borrow(CopyId("C1"), BOOKS[0], TODAY, "L1")
    with pytest.raises(HasOverdueLoans):
        m.borrow(CopyId("C2"), BOOKS[1], TODAY + timedelta(days=22), "L2")


def test_late_return_charges_a_fine_and_big_fines_block_borrowing():
    m = member()
    for i in range(2):
        m.borrow(CopyId(f"C{i}"), BOOKS[i], TODAY, f"L{i}")
    very_late = TODAY + timedelta(days=21 + 60)
    assert m.return_copy(CopyId("C0"), very_late, FinePolicy()) == Money.gbp("8.00")  # capped
    assert m.return_copy(CopyId("C1"), very_late, FinePolicy()) == Money.gbp("8.00")
    assert m.fines == Money.gbp("16.00")
    with pytest.raises(OutstandingFines):
        m.borrow(CopyId("C5"), BOOKS[5], very_late, "L5")

    m.pay(Money.gbp("6.01"))
    m.borrow(CopyId("C5"), BOOKS[5], very_late, "L5")  # now under the £10 limit
    events = m.pull_events()
    assert FinePaid(MemberId("M1"), Money(601)) in events
    assert sum(isinstance(e, CopyReturned) for e in events) == 2


def test_cannot_overpay_or_pay_nothing():
    m = member()
    with pytest.raises(ValueError):
        m.pay(Money(1))
    with pytest.raises(ValueError):
        m.pay(Money.zero())


def test_renewal_rules():
    m = member()
    m.borrow(CopyId("C1"), BOOKS[0], TODAY, "L1")
    first = m.renew(CopyId("C1"), TODAY + timedelta(days=20), title_has_holds=False)
    assert first == TODAY + timedelta(days=42)
    m.renew(CopyId("C1"), TODAY + timedelta(days=40), title_has_holds=False)
    with pytest.raises(RenewalNotAllowed, match="2 times"):
        m.renew(CopyId("C1"), TODAY + timedelta(days=41), title_has_holds=False)
    assert isinstance(m.pull_events()[-1], LoanRenewed)


def test_cannot_renew_when_someone_is_waiting():
    m = member()
    m.borrow(CopyId("C1"), BOOKS[0], TODAY, "L1")
    with pytest.raises(RenewalNotAllowed, match="waiting"):
        m.renew(CopyId("C1"), TODAY, title_has_holds=True)


def test_loans_are_read_only_from_outside():
    m = member()
    m.borrow(CopyId("C1"), BOOKS[0], TODAY, "L1")
    assert isinstance(m.loans, tuple)
    with pytest.raises(NoSuchLoan):
        m.return_copy(CopyId("nope"), TODAY, FinePolicy())


def test_entities_are_equal_by_identity_not_by_values():
    a = Loan("L1", CopyId("C1"), BOOKS[0], TODAY, TODAY)
    b = Loan("L1", CopyId("C2"), BOOKS[1], TODAY, TODAY + timedelta(days=5))
    c = Loan("L2", CopyId("C1"), BOOKS[0], TODAY, TODAY)
    assert a == b  # same loan, details changed
    assert a != c  # different loan, same details


@pytest.mark.parametrize(("days_late", "fine"), [(0, 0), (1, 0), (2, 25), (10, 225), (99, 800)])
def test_fine_policy(days_late, fine):
    due = TODAY
    assert FinePolicy().fine_for(due, due + timedelta(days=days_late)) == Money(fine)
