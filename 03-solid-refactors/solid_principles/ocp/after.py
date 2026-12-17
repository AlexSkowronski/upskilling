"""AFTER: new promotions are *added*, not edited in.

Each promotion is a small class with one method, ``discount(cart)``. A registry maps the
config's ``"type"`` to a class (the Factory pattern from topic 01). ``total_discount`` never
changes again: a new promotion type is a new class with ``@promotion("name")``, and the
existing ones aren't touched, so they can't be broken.

OCP doesn't mean "never edit anything". Bug fixes still edit code. It means the *expected*
kind of change (another promotion) shouldn't require editing code that already works.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Protocol

from solid_principles.ocp.before import CartItem

CENTS = Decimal("0.01")


class Promotion(Protocol):
    def discount(self, cart: Sequence[CartItem]) -> Decimal: ...


_REGISTRY: dict[str, Callable[..., Promotion]] = {}


def promotion[T](name: str) -> Callable[[type[T]], type[T]]:
    def register(cls: type[T]) -> type[T]:
        _REGISTRY[name] = cls  # type: ignore[assignment]
        return cls

    return register


def from_config(config: Mapping[str, Any]) -> Promotion:
    options = {k: v for k, v in config.items() if k != "type"}
    try:
        cls = _REGISTRY[config["type"]]
    except KeyError:
        raise ValueError(f"Unknown promotion type {config['type']!r}") from None
    return cls(**options)


def _subtotal(cart: Sequence[CartItem]) -> Decimal:
    return sum((item.line_total for item in cart), Decimal("0"))


@promotion("percent_off")
@dataclass(frozen=True)
class PercentOff:
    percent: int

    def discount(self, cart: Sequence[CartItem]) -> Decimal:
        return _subtotal(cart) * Decimal(self.percent) / 100


@promotion("fixed_off")
@dataclass(frozen=True)
class FixedOff:
    amount: str
    min_spend: str | int = 0

    def discount(self, cart: Sequence[CartItem]) -> Decimal:
        if _subtotal(cart) >= Decimal(self.min_spend):
            return Decimal(self.amount)
        return Decimal("0")


@promotion("buy_x_get_y")
@dataclass(frozen=True)
class BuyXGetY:
    sku: str
    buy: int
    free: int

    def discount(self, cart: Sequence[CartItem]) -> Decimal:
        group = self.buy + self.free
        return sum(
            ((i.quantity // group) * self.free * i.unit_price for i in cart if i.sku == self.sku),
            Decimal("0"),
        )


@promotion("category_percent")
@dataclass(frozen=True)
class CategoryPercent:
    category: str
    percent: int

    def discount(self, cart: Sequence[CartItem]) -> Decimal:
        in_category = _subtotal([i for i in cart if i.category == self.category])
        return in_category * Decimal(self.percent) / 100


def total_discount(cart: Sequence[CartItem], promotions: Sequence[Promotion]) -> Decimal:
    """Closed for modification: knows nothing about any specific promotion."""
    discount = sum((p.discount(cart) for p in promotions), Decimal("0"))
    return min(discount, _subtotal(cart)).quantize(CENTS, ROUND_HALF_UP)
