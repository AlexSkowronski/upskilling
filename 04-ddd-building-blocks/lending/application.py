"""Application service: orchestrates use cases, but contains no business rules itself.

Each method follows the same shape:

1. Load **one** aggregate from its repository.
2. Call a method on it; the aggregate enforces the rules.
3. Save it (optimistic concurrency checks happen here).
4. Publish the events it recorded.

Changes that span aggregates happen in **event handlers**, as separate steps. Returning a
copy changes the ``Member``; the ``CopyReturned`` event then moves the ``HoldQueue``. In a
real system those handlers would usually run asynchronously from a queue (see topic 06, the
outbox pattern), so the two aggregates are *eventually* consistent.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable
from datetime import date

from lending.events import CopyBorrowed, CopyReturned, DomainEvent, HoldReady
from lending.membership_acl import BorrowerProfile
from lending.model import AggregateRoot, HoldQueue, LendingError, Loan, Member
from lending.policies import FinePolicy
from lending.repositories import InMemoryRepository, hold_queue_repository, member_repository
from lending.value_objects import CopyId, Isbn, MemberId, Money


class CopyReserved(LendingError):
    pass


class EventDispatcher:
    """Runs handlers for each event. Events raised *by handlers* are queued, not nested,
    so a long chain of reactions runs in order without deep recursion."""

    def __init__(self) -> None:
        self._handlers: dict[type, list[Callable[[DomainEvent], None]]] = defaultdict(list)
        self._pending: deque[DomainEvent] = deque()
        self._dispatching = False
        self.history: list[DomainEvent] = []

    def subscribe[E: DomainEvent](self, event_type: type[E], handler: Callable[[E], None]) -> None:
        self._handlers[event_type].append(handler)  # type: ignore[arg-type]

    def publish(self, events: list[DomainEvent]) -> None:
        self._pending.extend(events)
        if self._dispatching:
            return
        self._dispatching = True
        try:
            while self._pending:
                event = self._pending.popleft()
                self.history.append(event)
                for handler in self._handlers[type(event)]:
                    handler(event)
        finally:
            self._dispatching = False


class LendingService:
    def __init__(
        self,
        members: InMemoryRepository[MemberId, Member],
        holds: InMemoryRepository[Isbn, HoldQueue],
        dispatcher: EventDispatcher,
        clock: Callable[[], date],
        new_id: Callable[[], str],
        policy: FinePolicy | None = None,
    ) -> None:
        self._members = members
        self._holds = holds
        self._dispatcher = dispatcher
        self._clock = clock
        self._new_id = new_id
        self._policy = policy or FinePolicy()

    # --- Use cases -------------------------------------------------------------------

    def register(self, profile: BorrowerProfile) -> None:
        self._members.add(Member(profile.member_id, profile.loan_limit))

    def borrow(self, member_id: MemberId, copy_id: CopyId, isbn: Isbn) -> Loan:
        today = self._clock()
        queue = self._holds.find(isbn)
        reserved_for = queue.reserved_for(copy_id, today) if queue else None
        if reserved_for is not None and reserved_for != member_id:
            raise CopyReserved(f"{copy_id} is being held for another member")

        member = self._members.get(member_id)
        loan = member.borrow(copy_id, isbn, today, loan_id=self._new_id())
        self._commit(self._members, member)
        return loan

    def renew(self, member_id: MemberId, copy_id: CopyId) -> date:
        member = self._members.get(member_id)
        isbn = next((loan.isbn for loan in member.loans if loan.copy_id == copy_id), None)
        queue = self._holds.find(isbn) if isbn else None
        has_holds = bool(queue and queue.has_waiting)
        due_on = member.renew(copy_id, self._clock(), title_has_holds=has_holds)
        self._commit(self._members, member)
        return due_on

    def return_copy(self, member_id: MemberId, copy_id: CopyId) -> Money:
        member = self._members.get(member_id)
        fine = member.return_copy(copy_id, self._clock(), self._policy)
        self._commit(self._members, member)
        return fine

    def pay(self, member_id: MemberId, amount: Money) -> None:
        member = self._members.get(member_id)
        member.pay(amount)
        self._commit(self._members, member)

    def place_hold(self, member_id: MemberId, isbn: Isbn) -> int:
        self._members.get(member_id)  # must be a known member
        queue = self._holds.find(isbn)
        if queue is None:
            queue = HoldQueue(isbn)
            self._holds.add(queue)
            queue = self._holds.get(isbn)
        position = queue.place(member_id)
        self._commit(self._holds, queue)
        return position

    # --- Event handlers: the cross-aggregate reactions ----------------------------------

    def on_copy_returned(self, event: CopyReturned) -> None:
        queue = self._holds.find(event.isbn)
        if queue is not None and queue.copy_returned(event.copy_id, self._clock()):
            self._commit(self._holds, queue)

    def on_copy_borrowed(self, event: CopyBorrowed) -> None:
        queue = self._holds.find(event.isbn)
        if queue is not None and queue.reserved_for(event.copy_id, self._clock()):
            queue.collected(event.copy_id)
            self._commit(self._holds, queue)

    # --- Plumbing ----------------------------------------------------------------------

    def _commit[K, A: AggregateRoot](self, repo: InMemoryRepository[K, A], aggregate: A) -> None:
        events = aggregate.pull_events()  # take them before saving, publish only after
        repo.save(aggregate)
        self._dispatcher.publish(events)


def build_lending(
    clock: Callable[[], date],
    new_id: Callable[[], str],
    notify: Callable[[HoldReady], None],
    policy: FinePolicy | None = None,
) -> tuple[LendingService, EventDispatcher]:
    """Composition root: wire repositories, the service and the event handlers together."""
    dispatcher = EventDispatcher()
    service = LendingService(
        member_repository(), hold_queue_repository(), dispatcher, clock, new_id, policy
    )
    dispatcher.subscribe(CopyReturned, service.on_copy_returned)
    dispatcher.subscribe(CopyBorrowed, service.on_copy_borrowed)
    dispatcher.subscribe(HoldReady, notify)
    return service, dispatcher
