"""Contract tests: one suite, run against the fake AND the real adapter.

Fakes are only useful if they behave like the real thing. If the fake drifts (say it starts
charging twice for a repeated idempotency key, when the provider doesn't), every test built
on it gives false confidence.

So the same contract runs against:
* ``FakePaymentGateway`` (used by the renewal tests), and
* ``HttpPaymentGateway``, the real adapter, talking to ``RecordedSandbox``, which replays
  responses captured from the provider's sandbox (``recordings/sandbox.json``).

In a real project you'd also run the contract against the live sandbox in a nightly CI job,
to catch the provider changing behaviour.
"""

import copy
import json
from pathlib import Path

import pytest
from subscriptions.fakes import FakePaymentGateway
from subscriptions.gateway import GatewayError, HttpPaymentGateway

RECORDINGS = json.loads((Path(__file__).parent / "recordings" / "sandbox.json").read_text())
DECLINER = RECORDINGS["decline_trigger_customer"]


class RecordedSandbox:
    """Replays recorded responses, keeping the provider's idempotency behaviour."""

    def __init__(self) -> None:
        self.charges_taken = 0
        self._by_key: dict[str, tuple[int, dict]] = {}
        self._n = 0

    def post(self, path: str, payload: dict) -> tuple[int, dict]:
        assert path == "/v1/charges"
        key = payload["idempotency_key"]
        if key in self._by_key:
            status, body = self._by_key[key]
            return (409 if status == 201 else status), body
        if payload["customer"] == DECLINER:
            response = RECORDINGS["charge_declined"]
            status, body = response["status"], copy.deepcopy(response["body"])
        else:
            response = RECORDINGS["charge_succeeded"]
            self._n += 1
            self.charges_taken += 1
            body = copy.deepcopy(response["body"]) | {
                "id": f"{response['body']['id']}_{self._n}", "amount": payload["amount"],
            }
            status = response["status"]
        self._by_key[key] = (status, body)
        return status, body


@pytest.fixture(params=["fake", "http_adapter_with_recordings"])
def gateway_and_count(request):
    if request.param == "fake":
        fake = FakePaymentGateway(declining={DECLINER})
        return fake, lambda: len(fake.charges)
    sandbox = RecordedSandbox()
    return HttpPaymentGateway(sandbox.post), lambda: sandbox.charges_taken


def test_contract_successful_charge(gateway_and_count):
    gateway, charges = gateway_and_count
    result = gateway.charge(1200, "ada@example.com", idempotency_key="k1")
    assert result.ok and result.reference
    assert charges() == 1


def test_contract_decline(gateway_and_count):
    gateway, charges = gateway_and_count
    result = gateway.charge(1200, DECLINER, idempotency_key="k1")
    assert (result.ok, result.decline_reason) == (False, "card_declined")
    assert charges() == 0


def test_contract_repeated_key_charges_once_and_replays_the_result(gateway_and_count):
    gateway, charges = gateway_and_count
    first = gateway.charge(1200, "ada@example.com", idempotency_key="k1")
    second = gateway.charge(1200, "ada@example.com", idempotency_key="k1")
    assert first == second
    assert charges() == 1


def test_contract_repeated_key_after_a_decline_is_still_a_decline(gateway_and_count):
    gateway, _ = gateway_and_count
    gateway.charge(1200, DECLINER, idempotency_key="k1")
    assert not gateway.charge(1200, DECLINER, idempotency_key="k1").ok


def test_contract_different_keys_are_different_charges(gateway_and_count):
    gateway, charges = gateway_and_count
    a = gateway.charge(1200, "ada@example.com", idempotency_key="k1")
    b = gateway.charge(1200, "ada@example.com", idempotency_key="k2")
    assert a.reference != b.reference
    assert charges() == 2


def test_contract_rejects_non_positive_amounts(gateway_and_count):
    gateway, _ = gateway_and_count
    with pytest.raises(ValueError):
        gateway.charge(0, "ada@example.com", idempotency_key="k1")


def test_adapter_surfaces_unexpected_responses():
    gateway = HttpPaymentGateway(lambda path, payload: (500, {"error": "boom"}))
    with pytest.raises(GatewayError):
        gateway.charge(100, "ada@example.com", idempotency_key="k1")
