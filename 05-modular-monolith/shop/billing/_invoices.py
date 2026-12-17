"""PRIVATE to billing: the invoice model, including how VAT is worked out."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

VAT_RATE = Decimal("0.20")


@dataclass
class Invoice:
    invoice_id: str
    order_id: str
    customer_id: str
    net: Decimal
    paid: bool = False

    @property
    def vat(self) -> Decimal:
        return (self.net * VAT_RATE).quantize(Decimal("0.01"), ROUND_HALF_UP)

    @property
    def gross(self) -> Decimal:
        return self.net + self.vat
