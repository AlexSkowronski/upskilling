"""The code under test: monthly subscription renewals.

Rules:
* A subscription is due when its ``renews_on`` date has arrived.
* Charge the plan price, with an idempotency key of ``"<sub_id>:<renews_on>"``, so a re-run
  of the same day's job can't charge twice.
* Success: move ``renews_on`` forward one month, reset failures, email a receipt.
* Decline: count the failure and mark the subscription past due. On the 3rd failure,
  cancel it and email the customer.

There are two versions with **identical behaviour**. ``RenewalServiceV2`` is a pure
performance refactor: it loads due subscriptions in one query and saves them in one batch.
The test suites show which kind of test survives that refactor (see the README).
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Protocol

MAX_FAILED_ATTEMPTS = 3


class Status(StrEnum):
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELLED = "cancelled"


@dataclass
class Subscription:
    sub_id: str
    email: str
    price_pence: int
    renews_on: date
    status: Status = Status.ACTIVE
    failed_attempts: int = 0


@dataclass(frozen=True)
class ChargeResult:
    ok: bool
    reference: str | None = None
    decline_reason: str | None = None


@dataclass
class RenewalReport:
    renewed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    cancelled: list[str] = field(default_factory=list)


class SubscriptionRepository(Protocol):
    def ids_due(self, today: date) -> list[str]: ...  # used by V1

    def get(self, sub_id: str) -> Subscription: ...  # used by V1

    def save(self, sub: Subscription) -> None: ...  # used by V1

    def due(self, today: date) -> list[Subscription]: ...  # used by V2

    def save_all(self, subs: Iterable[Subscription]) -> None: ...  # used by V2


class PaymentGateway(Protocol):
    def charge(self, amount_pence: int, customer: str, idempotency_key: str) -> ChargeResult: ...


class Mailer(Protocol):
    def send(self, to: str, subject: str) -> None: ...


def add_month(day: date) -> date:
    """31 Jan → 28/29 Feb: clamp to the last day of the next month."""
    year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def renew_one(
    sub: Subscription, gateway: PaymentGateway, mailer: Mailer, report: RenewalReport
) -> None:
    """The shared rules for one subscription. Both versions call this."""
    key = f"{sub.sub_id}:{sub.renews_on.isoformat()}"
    result = gateway.charge(sub.price_pence, sub.email, idempotency_key=key)
    if result.ok:
        sub.renews_on = add_month(sub.renews_on)
        sub.status, sub.failed_attempts = Status.ACTIVE, 0
        mailer.send(sub.email, f"Receipt: £{sub.price_pence / 100:.2f}")
        report.renewed.append(sub.sub_id)
        return
    sub.failed_attempts += 1
    if sub.failed_attempts >= MAX_FAILED_ATTEMPTS:
        sub.status = Status.CANCELLED
        mailer.send(sub.email, "Your subscription has been cancelled")
        report.cancelled.append(sub.sub_id)
    else:
        sub.status = Status.PAST_DUE
        report.failed.append(sub.sub_id)


class RenewalService:
    """V1: one query per subscription, one save per subscription."""

    def __init__(self, repo: SubscriptionRepository, gateway: PaymentGateway, mailer: Mailer):
        self._repo, self._gateway, self._mailer = repo, gateway, mailer

    def run(self, today: date) -> RenewalReport:
        report = RenewalReport()
        for sub_id in self._repo.ids_due(today):
            sub = self._repo.get(sub_id)
            renew_one(sub, self._gateway, self._mailer, report)
            self._repo.save(sub)
        return report


class RenewalServiceV2:
    """V2: the same behaviour, but one query to load and one batch to save."""

    def __init__(self, repo: SubscriptionRepository, gateway: PaymentGateway, mailer: Mailer):
        self._repo, self._gateway, self._mailer = repo, gateway, mailer

    def run(self, today: date) -> RenewalReport:
        report = RenewalReport()
        subs = self._repo.due(today)
        for sub in subs:
            renew_one(sub, self._gateway, self._mailer, report)
        self._repo.save_all(subs)
        return report
