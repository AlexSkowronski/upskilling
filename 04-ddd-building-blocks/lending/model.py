"""Entities and aggregates.

* **Entity** (``Loan``): has an identity that lasts while its details change. Two loans with
  the same dates are still different loans, so equality is by ``loan_id`` only.
* **Aggregate** (``Member``, ``HoldQueue``): a cluster of objects changed together through one
  *root*. Outside code never edits a ``Loan`` directly; it asks the ``Member``, which checks
  every rule (invariant) before changing anything. One aggregate = one consistency boundary
  = one transaction.
* **Between aggregates**, there are no direct references, only ids, and changes spread via
  domain events. Returning a book (``Member``) and moving the hold queue (``HoldQueue``) are
  two separate transactions, linked by the ``CopyReturned`` event.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from lending.events import (
    CopyBorrowed,
    CopyReturned,
    DomainEvent,
    FinePaid,
    HoldPlaced,
    HoldReady,
    LoanRenewed,
)
from lending.policies import FinePolicy
from lending.value_objects import CopyId, Isbn, MemberId, Money

# --- Errors: each names a broken business rule -------------------------------------------


class LendingError(Exception):
    pass


class LoanLimitReached(LendingError):
    pass


class OutstandingFines(LendingError):
    pass


class HasOverdueLoans(LendingError):
    pass


class AlreadyBorrowingTitle(LendingError):
    pass


class RenewalNotAllowed(LendingError):
    pass


class NoSuchLoan(LendingError):
    pass


class HoldError(LendingError):
    pass


# --- Aggregate base: records events for the application to publish -----------------------


class AggregateRoot:
    def __init__(self) -> None:
        self.version = 0  # used by repositories for optimistic concurrency
        self._events: list[DomainEvent] = []

    def _record(self, event: DomainEvent) -> None:
        self._events.append(event)

    def pull_events(self) -> list[DomainEvent]:
        events, self._events = self._events, []
        return events


# --- Entity inside the Member aggregate --------------------------------------------------


@dataclass(eq=False)
class Loan:
    loan_id: str
    copy_id: CopyId
    isbn: Isbn
    borrowed_on: date
    due_on: date
    renewals: int = 0

    def is_overdue(self, today: date) -> bool:
        return today > self.due_on

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Loan) and other.loan_id == self.loan_id

    def __hash__(self) -> int:
        return hash(self.loan_id)


# --- Member aggregate --------------------------------------------------------------------


class Member(AggregateRoot):
    FINE_LIMIT = Money.gbp("10.00")
    LOAN_PERIOD = timedelta(days=21)
    MAX_RENEWALS = 2

    def __init__(self, member_id: MemberId, loan_limit: int = 5) -> None:
        super().__init__()
        self.member_id = member_id
        self.loan_limit = loan_limit
        self.fines = Money.zero()
        self._loans: dict[CopyId, Loan] = {}

    @property
    def loans(self) -> tuple[Loan, ...]:
        """A read-only view: callers can look, but changes go through the root's methods."""
        return tuple(self._loans.values())

    def borrow(self, copy_id: CopyId, isbn: Isbn, today: date, loan_id: str) -> Loan:
        # Invariants: every rule is checked here, so no caller can skip one.
        if len(self._loans) >= self.loan_limit:
            raise LoanLimitReached(f"Limit of {self.loan_limit} loans reached")
        if self.fines >= self.FINE_LIMIT:
            raise OutstandingFines(f"Fines of {self.fines} must be paid first")
        if any(loan.is_overdue(today) for loan in self._loans.values()):
            raise HasOverdueLoans("Return overdue items first")
        if any(loan.isbn == isbn for loan in self._loans.values()):
            raise AlreadyBorrowingTitle(f"Already borrowing {isbn}")

        loan = Loan(loan_id, copy_id, isbn, today, today + self.LOAN_PERIOD)
        self._loans[copy_id] = loan
        self._record(CopyBorrowed(self.member_id, copy_id, isbn, loan.due_on))
        return loan

    def renew(self, copy_id: CopyId, today: date, title_has_holds: bool) -> date:
        # ``title_has_holds`` comes from another aggregate, so it's passed in rather than
        # fetched: an aggregate never loads other aggregates itself.
        loan = self._loan(copy_id)
        if loan.is_overdue(today):
            raise RenewalNotAllowed("Overdue loans can't be renewed")
        if loan.renewals >= self.MAX_RENEWALS:
            raise RenewalNotAllowed(f"Already renewed {self.MAX_RENEWALS} times")
        if title_has_holds:
            raise RenewalNotAllowed("Another member is waiting for this title")
        loan.renewals += 1
        loan.due_on = max(loan.due_on, today) + self.LOAN_PERIOD
        self._record(LoanRenewed(self.member_id, copy_id, loan.due_on))
        return loan.due_on

    def return_copy(self, copy_id: CopyId, today: date, policy: FinePolicy) -> Money:
        loan = self._loan(copy_id)
        fine = policy.fine_for(loan.due_on, today)
        self.fines += fine
        del self._loans[copy_id]
        self._record(CopyReturned(self.member_id, copy_id, loan.isbn, fine))
        return fine

    def pay(self, amount: Money) -> None:
        if not amount:
            raise ValueError("Payment must be more than zero")
        if amount > self.fines:
            raise ValueError(f"Can't pay {amount}; only {self.fines} is owed")
        self.fines -= amount
        self._record(FinePaid(self.member_id, amount))

    def _loan(self, copy_id: CopyId) -> Loan:
        try:
            return self._loans[copy_id]
        except KeyError:
            raise NoSuchLoan(f"{self.member_id} has not borrowed {copy_id}") from None


# --- HoldQueue aggregate: one per title --------------------------------------------------


@dataclass
class _ReadyHold:
    member_id: MemberId
    copy_id: CopyId
    collect_by: date


class HoldQueue(AggregateRoot):
    COLLECTION_WINDOW = timedelta(days=7)

    def __init__(self, isbn: Isbn) -> None:
        super().__init__()
        self.isbn = isbn
        self._waiting: list[MemberId] = []
        self._ready: dict[CopyId, _ReadyHold] = {}

    @property
    def waiting(self) -> tuple[MemberId, ...]:
        return tuple(self._waiting)

    @property
    def has_waiting(self) -> bool:
        return bool(self._waiting)

    def place(self, member_id: MemberId) -> int:
        if member_id in self._waiting or any(
            h.member_id == member_id for h in self._ready.values()
        ):
            raise HoldError(f"{member_id} already has a hold on {self.isbn}")
        self._waiting.append(member_id)
        self._record(HoldPlaced(member_id, self.isbn))
        return len(self._waiting)  # position in the queue

    def cancel(self, member_id: MemberId) -> None:
        if member_id not in self._waiting:
            raise HoldError(f"{member_id} has no hold on {self.isbn}")
        self._waiting.remove(member_id)

    def copy_returned(self, copy_id: CopyId, today: date) -> MemberId | None:
        """Reserve the returned copy for the next member in line, if anyone is waiting."""
        if not self._waiting:
            return None
        member_id = self._waiting.pop(0)
        hold = _ReadyHold(member_id, copy_id, today + self.COLLECTION_WINDOW)
        self._ready[copy_id] = hold
        self._record(HoldReady(member_id, self.isbn, copy_id, hold.collect_by))
        return member_id

    def reserved_for(self, copy_id: CopyId, today: date) -> MemberId | None:
        hold = self._ready.get(copy_id)
        if hold is None or today > hold.collect_by:
            return None
        return hold.member_id

    def collected(self, copy_id: CopyId) -> None:
        self._ready.pop(copy_id, None)
