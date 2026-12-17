"""Domain events: facts about something that happened in the domain, named in the past tense.

Aggregates *record* events as they change; the application publishes them after saving.
Other parts of the system react (send an email, move a hold queue) without the aggregate
knowing they exist.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from lending.value_objects import CopyId, Isbn, MemberId, Money


@dataclass(frozen=True)
class DomainEvent:
    pass


@dataclass(frozen=True)
class CopyBorrowed(DomainEvent):
    member_id: MemberId
    copy_id: CopyId
    isbn: Isbn
    due_on: date


@dataclass(frozen=True)
class LoanRenewed(DomainEvent):
    member_id: MemberId
    copy_id: CopyId
    due_on: date


@dataclass(frozen=True)
class CopyReturned(DomainEvent):
    member_id: MemberId
    copy_id: CopyId
    isbn: Isbn
    fine: Money


@dataclass(frozen=True)
class FinePaid(DomainEvent):
    member_id: MemberId
    amount: Money


@dataclass(frozen=True)
class HoldPlaced(DomainEvent):
    member_id: MemberId
    isbn: Isbn


@dataclass(frozen=True)
class HoldReady(DomainEvent):
    member_id: MemberId
    isbn: Isbn
    copy_id: CopyId
    collect_by: date
