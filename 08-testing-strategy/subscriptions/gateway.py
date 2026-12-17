"""The real payment gateway adapter, over a minimal HTTP-like ``post`` function.

Its responses follow the (made-up) provider's documented API:

* ``201`` with ``{"id": ...}``: charged
* ``402`` with ``{"error": {"code": ...}}``: declined
* ``409`` with the *original* charge: the idempotency key was already used, so nothing new
  was charged. (A repeated key for a declined charge replays the original ``402``.)
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from subscriptions.renewals import ChargeResult

type Post = Callable[[str, dict[str, Any]], tuple[int, dict[str, Any]]]


class GatewayError(Exception):
    pass


class HttpPaymentGateway:
    def __init__(self, post: Post) -> None:
        self._post = post

    def charge(self, amount_pence: int, customer: str, idempotency_key: str) -> ChargeResult:
        if amount_pence <= 0:
            raise ValueError("amount must be positive")
        status, body = self._post(
            "/v1/charges",
            {"amount": amount_pence, "currency": "gbp", "customer": customer,
             "idempotency_key": idempotency_key},
        )
        if status in (201, 409):
            return ChargeResult(ok=True, reference=body["id"])
        if status == 402:
            return ChargeResult(ok=False, decline_reason=body["error"]["code"])
        raise GatewayError(f"Unexpected response {status}: {body}")
