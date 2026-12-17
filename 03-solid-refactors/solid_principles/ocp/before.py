"""BEFORE: every new promotion type means editing this function.

Marketing invents a new promotion every few weeks. Each one adds a branch here, so this
function is edited constantly, grows without limit, and each edit risks breaking a
promotion that already works. It's *closed for extension* and *open for modification*,
the reverse of what you want.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

CENTS = Decimal("0.01")


@dataclass(frozen=True)
class CartItem:
    sku: str
    category: str
    unit_price: Decimal
    quantity: int

    @property
    def line_total(self) -> Decimal:
        return self.unit_price * self.quantity


def total_discount(cart: Sequence[CartItem], promotions: Sequence[Mapping[str, Any]]) -> Decimal:
    subtotal = sum((item.line_total for item in cart), Decimal("0"))
    discount = Decimal("0")
    for promo in promotions:
        kind = promo["type"]
        if kind == "percent_off":
            discount += subtotal * Decimal(promo["percent"]) / 100
        elif kind == "fixed_off":
            if subtotal >= Decimal(promo.get("min_spend", 0)):
                discount += Decimal(promo["amount"])
        elif kind == "buy_x_get_y":
            for item in cart:
                if item.sku == promo["sku"]:
                    group = promo["buy"] + promo["free"]
                    discount += (item.quantity // group) * promo["free"] * item.unit_price
        elif kind == "category_percent":
            in_category = sum(
                (i.line_total for i in cart if i.category == promo["category"]), Decimal("0")
            )
            discount += in_category * Decimal(promo["percent"]) / 100
        else:
            raise ValueError(f"Unknown promotion type {kind!r}")
    return min(discount, subtotal).quantize(CENTS, ROUND_HALF_UP)
