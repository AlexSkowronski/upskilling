"""AFTER: model the capabilities honestly, so every subtype keeps every promise.

The real problem was putting ``withdraw`` on the base class when not every account can
do it. Now:

* ``Account`` only promises what *all* accounts can do: ``deposit`` and ``charge_fee``.
* Instant withdrawal is a separate capability (``Withdrawable``), and only
  ``InstantAccessAccount`` has it.
* ``FixedTermDeposit`` offers ``close_at_maturity``, which is what it can really do.

Fee collection now works for every account, with no ``isinstance`` checks, and a type
checker will refuse ``pay_out(fixed_term_deposit, ...)`` before the code ever runs.

``tests/test_lsp.py`` runs the *same* contract tests against every subclass. That's the
practical way to check LSP: if a subclass can't pass its parent's tests, it isn't really a
subtype.
"""

from __future__ import annotations

from abc import ABC
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Protocol

from solid_principles.lsp.before import FundsLocked, InsufficientFunds


class Account(ABC):  # noqa: B024 - abstract by intent: only its subclasses are opened
    def __init__(self, account_id: str, balance: Decimal) -> None:
        self.account_id = account_id
        self.balance = balance

    def deposit(self, amount: Decimal) -> None:
        if amount <= 0:
            raise ValueError("Deposits must be positive")
        self.balance += amount

    def charge_fee(self, fee: Decimal) -> None:
        """Contract: always succeeds; the balance may go negative (arrears)."""
        self.balance -= fee


class Withdrawable(Protocol):
    def withdraw(self, amount: Decimal) -> None: ...


class InstantAccessAccount(Account):
    def __init__(self, account_id: str, balance: Decimal, rate: Decimal) -> None:
        super().__init__(account_id, balance)
        self.rate = rate

    def withdraw(self, amount: Decimal) -> None:
        if amount > self.balance:
            raise InsufficientFunds(self.account_id)
        self.balance -= amount


class FixedTermDeposit(Account):
    def __init__(self, account_id: str, balance: Decimal, matures_on: date) -> None:
        super().__init__(account_id, balance)
        self.matures_on = matures_on

    def close_at_maturity(self, today: date) -> Decimal:
        if today < self.matures_on:
            raise FundsLocked(f"{self.account_id} is locked until {self.matures_on}")
        paid_out, self.balance = self.balance, Decimal("0")
        return paid_out


def collect_monthly_fees(accounts: Iterable[Account], fee: Decimal) -> None:
    for account in accounts:
        account.charge_fee(fee)


def pay_out(account: Withdrawable, amount: Decimal) -> None:
    account.withdraw(amount)
