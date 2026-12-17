"""The same behaviour tested two ways, run against V1 and the refactored V2.

* **Mock-based tests** assert *how* the service talks to its dependencies: which methods were
  called, with which arguments, how many times. They pass for V1, and **fail for V2 even
  though V2 behaves identically**. They're marked ``xfail(strict=True)`` for V2, so the suite
  stays green while recording that fact: if they ever start passing, the test run fails.
* **Fake-based tests** assert *what happened*: the subscription's state and the emails sent.
  They pass for both versions, unchanged.

Rule of thumb: use fakes for your own collaborators (repositories, gateways), and keep mocks
for checking a call that *is* the behaviour, e.g. "an email was sent".
"""

from datetime import date
from unittest.mock import Mock, call

import pytest
from subscriptions.fakes import FakePaymentGateway, InMemorySubscriptions, RecordingMailer
from subscriptions.renewals import (
    ChargeResult,
    RenewalService,
    RenewalServiceV2,
    Status,
    Subscription,
)

TODAY = date(2026, 1, 31)
MOCK_BREAKS_ON_REFACTOR = pytest.mark.xfail(
    strict=True, reason="V2 is a pure refactor, but this test checks *calls*, not outcomes"
)
BOTH = [
    pytest.param(RenewalService, id="v1"),
    pytest.param(RenewalServiceV2, id="v2"),
]
BOTH_MOCK = [
    pytest.param(RenewalService, id="v1"),
    pytest.param(RenewalServiceV2, id="v2", marks=MOCK_BREAKS_ON_REFACTOR),
]


def sub(sub_id: str, email: str, **kw) -> Subscription:
    return Subscription(sub_id, email, price_pence=1200, renews_on=TODAY, **kw)


# --- Mock-based: written against V1's calls ---------------------------------------------


@pytest.mark.parametrize("service_cls", BOTH_MOCK)
def test_mock_renews_a_due_subscription(service_cls):
    repo = Mock()
    repo.ids_due.return_value = ["S1"]
    repo.get.return_value = sub("S1", "ada@example.com")
    gateway = Mock()
    gateway.charge.return_value = ChargeResult(ok=True, reference="ch_1")
    mailer = Mock()

    service_cls(repo, gateway, mailer).run(TODAY)

    repo.get.assert_called_once_with("S1")
    saved = repo.save.call_args.args[0]
    assert saved.renews_on == date(2026, 2, 28)
    mailer.send.assert_called_once_with("ada@example.com", "Receipt: £12.00")


@pytest.mark.parametrize("service_cls", BOTH_MOCK)
def test_mock_saves_each_subscription(service_cls):
    repo = Mock()
    repo.ids_due.return_value = ["S1", "S2"]
    repo.get.side_effect = [sub("S1", "a@x.com"), sub("S2", "b@x.com")]
    gateway = Mock()
    gateway.charge.return_value = ChargeResult(ok=True, reference="ch")

    service_cls(repo, gateway, Mock()).run(TODAY)

    assert repo.save.call_count == 2
    assert gateway.charge.call_args_list == [
        call(1200, "a@x.com", idempotency_key="S1:2026-01-31"),
        call(1200, "b@x.com", idempotency_key="S2:2026-01-31"),
    ]


# --- Fake-based: written against outcomes ---------------------------------------------


def run(service_cls, subs, declining=()):
    repo = InMemorySubscriptions(subs)
    gateway = FakePaymentGateway(declining)
    mailer = RecordingMailer()
    report = service_cls(repo, gateway, mailer).run(TODAY)
    return report, repo, gateway, mailer


@pytest.mark.parametrize("service_cls", BOTH)
def test_fake_renews_a_due_subscription(service_cls):
    report, repo, gateway, mailer = run(service_cls, [sub("S1", "ada@example.com")])
    assert report.renewed == ["S1"]
    assert repo.get("S1").renews_on == date(2026, 2, 28)  # 31 Jan + 1 month, clamped
    assert gateway.charges == [("ada@example.com", 1200)]
    assert mailer.sent == [("ada@example.com", "Receipt: £12.00")]


@pytest.mark.parametrize("service_cls", BOTH)
def test_fake_declines_mark_past_due_then_cancel_on_the_third(service_cls):
    report, repo, _, mailer = run(
        service_cls,
        [sub("S1", "a@x.com"), sub("S2", "b@x.com", failed_attempts=2, status=Status.PAST_DUE)],
        declining={"a@x.com", "b@x.com"},
    )
    assert (report.failed, report.cancelled) == (["S1"], ["S2"])
    assert repo.get("S1").status is Status.PAST_DUE
    assert repo.get("S2").status is Status.CANCELLED
    assert mailer.sent == [("b@x.com", "Your subscription has been cancelled")]


@pytest.mark.parametrize("service_cls", BOTH)
def test_fake_not_yet_due_and_cancelled_are_skipped(service_cls):
    report, _, gateway, _ = run(
        service_cls,
        [sub("S1", "a@x.com", status=Status.CANCELLED),
         Subscription("S2", "b@x.com", 1200, renews_on=date(2026, 2, 1))],
    )
    assert report.renewed == []
    assert gateway.charges == []


@pytest.mark.parametrize("service_cls", BOTH)
def test_fake_rerunning_the_same_day_never_charges_twice(service_cls):
    repo = InMemorySubscriptions([sub("S1", "a@x.com")])
    gateway, mailer = FakePaymentGateway(), RecordingMailer()
    service = service_cls(repo, gateway, mailer)
    service.run(TODAY)
    repo.save(sub("S1", "a@x.com"))  # simulate the save being lost, so S1 looks due again
    service.run(TODAY)
    assert gateway.charges == [("a@x.com", 1200)]  # the idempotency key protected us
