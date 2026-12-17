"""BEFORE: a subclass that breaks its parent's promise.

``Account.withdraw`` promises: "if there are enough funds, the money comes out".
``FixedTermDeposit`` inherits from ``Account`` (it *is* an account, after all) but its
``withdraw`` always raises, because the money is locked until maturity.

Any code written against ``Account`` is now wrong for one subclass. ``collect_monthly_fees``
blows up part-way through a batch, leaving some customers charged and others not. The
usual "fix" is ``if isinstance(account, FixedTermDeposit)`` sprinkled around the codebase,
which is exactly the coupling inheritance was supposed to remove.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal


class InsufficientFunds(Exception):
    pass


class FundsLocked(Exception):
    pass


class Account:
    def __init__(self, account_id: str, balance: Decimal) -> None:
        self.account_id = account_id
        self.balance = balance

    def deposit(self, amount: Decimal) -> None:
        self.balance += amount

    def withdraw(self, amount: Decimal) -> None:
        """Contract: succeeds whenever ``amount <= balance``."""
        if amount > self.balance:
            raise InsufficientFunds(self.account_id)
        self.balance -= amount


class SavingsAccount(Account):
    def __init__(self, account_id: str, balance: Decimal, rate: Decimal) -> None:
        super().__init__(account_id, balance)
        self.rate = rate


class FixedTermDeposit(Account):
    def __init__(self, account_id: str, balance: Decimal, matures_on: date) -> None:
        super().__init__(account_id, balance)
        self.matures_on = matures_on

    def withdraw(self, amount: Decimal) -> None:
        # Strengthens the precondition: the parent never said "might always refuse".
        raise FundsLocked(f"{self.account_id} is locked until {self.matures_on}")


def collect_monthly_fees(accounts: Iterable[Account], fee: Decimal) -> None:
    for account in accounts:
        account.withdraw(fee)
