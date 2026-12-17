"""In-memory fakes: working, lightweight versions of the real dependencies.

A fake behaves like the real thing (state goes in, the same state comes out), so tests check
*outcomes* ("the subscription renewed and a receipt was sent"), not *interactions* ("``save``
was called twice with these arguments"). The ``FakePaymentGateway`` is kept honest by the
contract tests in ``tests/test_payment_contract.py``, which run against the real adapter too.
"""

from __future__ import annotations

import copy
import itertools
from collections.abc import Iterable
from datetime import date

from subscriptions.renewals import ChargeResult, Status, Subscription


class InMemorySubscriptions:
    def __init__(self, subs: Iterable[Subscription] = ()) -> None:
        self._subs = {s.sub_id: copy.deepcopy(s) for s in subs}

    def _is_due(self, sub: Subscription, today: date) -> bool:
        return sub.status is not Status.CANCELLED and sub.renews_on <= today

    def ids_due(self, today: date) -> list[str]:
        return sorted(s.sub_id for s in self._subs.values() if self._is_due(s, today))

    def get(self, sub_id: str) -> Subscription:
        return copy.deepcopy(self._subs[sub_id])

    def save(self, sub: Subscription) -> None:
        self._subs[sub.sub_id] = copy.deepcopy(sub)

    def due(self, today: date) -> list[Subscription]:
        return [self.get(i) for i in self.ids_due(today)]

    def save_all(self, subs: Iterable[Subscription]) -> None:
        for sub in subs:
            self.save(sub)


class FakePaymentGateway:
    """Declines customers in ``declining``; replays the same result for a repeated key."""

    def __init__(self, declining: Iterable[str] = ()) -> None:
        self.declining = set(declining)
        self.charges: list[tuple[str, int]] = []  # successful charges actually taken
        self._by_key: dict[str, ChargeResult] = {}
        self._ids = itertools.count(1)

    def charge(self, amount_pence: int, customer: str, idempotency_key: str) -> ChargeResult:
        if idempotency_key in self._by_key:
            return self._by_key[idempotency_key]
        if amount_pence <= 0:
            raise ValueError("amount must be positive")
        if customer in self.declining:
            result = ChargeResult(ok=False, decline_reason="card_declined")
        else:
            result = ChargeResult(ok=True, reference=f"ch_{next(self._ids)}")
            self.charges.append((customer, amount_pence))
        self._by_key[idempotency_key] = result
        return result


class RecordingMailer:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, to: str, subject: str) -> None:
        self.sent.append((to, subject))
