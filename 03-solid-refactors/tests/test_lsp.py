from datetime import date
from decimal import Decimal as D

import pytest
from solid_principles.lsp import after, before


def test_before_a_subclass_breaks_code_written_for_the_parent():
    accounts = [
        before.SavingsAccount("A", D("100"), rate=D("0.03")),
        before.FixedTermDeposit("B", D("5000"), matures_on=date(2027, 1, 1)),
        before.SavingsAccount("C", D("100"), rate=D("0.03")),
    ]
    with pytest.raises(before.FundsLocked):
        before.collect_monthly_fees(accounts, D("2"))
    # Half-finished batch: A was charged, C never was.
    assert [a.balance for a in accounts] == [D("98"), D("5000"), D("100")]


def test_after_fee_collection_works_for_every_account():
    accounts = [
        after.InstantAccessAccount("A", D("100"), rate=D("0.03")),
        after.FixedTermDeposit("B", D("5000"), matures_on=date(2027, 1, 1)),
        after.InstantAccessAccount("C", D("1"), rate=D("0.03")),
    ]
    after.collect_monthly_fees(accounts, D("2"))
    assert [a.balance for a in accounts] == [D("98"), D("4998"), D("-1")]


# --- Contract tests: every Account subclass must pass the base class's promises ----------

SUBTYPES = [
    lambda: after.InstantAccessAccount("X", D("50"), rate=D("0.01")),
    lambda: after.FixedTermDeposit("X", D("50"), matures_on=date(2027, 1, 1)),
]


@pytest.fixture(params=SUBTYPES, ids=["instant_access", "fixed_term"])
def account(request) -> after.Account:
    return request.param()


def test_contract_deposit_increases_balance(account):
    account.deposit(D("10"))
    assert account.balance == D("60")


def test_contract_deposit_rejects_non_positive(account):
    with pytest.raises(ValueError):
        account.deposit(D("0"))


def test_contract_fees_always_succeed(account):
    account.charge_fee(D("80"))
    assert account.balance == D("-30")


# --- Capabilities that only some accounts have -------------------------------------------


def test_only_withdrawable_accounts_can_pay_out():
    instant = after.InstantAccessAccount("A", D("100"), rate=D("0"))
    after.pay_out(instant, D("40"))
    assert instant.balance == D("60")
    assert not hasattr(after.FixedTermDeposit, "withdraw")  # a type checker would catch misuse


def test_fixed_term_closes_only_at_maturity():
    deposit = after.FixedTermDeposit("B", D("5000"), matures_on=date(2027, 1, 1))
    with pytest.raises(after.FundsLocked):
        deposit.close_at_maturity(date(2026, 12, 31))
    assert deposit.close_at_maturity(date(2027, 1, 1)) == D("5000")
    assert deposit.balance == D("0")
