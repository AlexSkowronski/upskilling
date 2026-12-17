"""PUBLIC events published by the ordering module. Part of its contract, like ``api.py``."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class OrderedItem:
    sku: str
    quantity: int
    unit_price: Decimal


@dataclass(frozen=True)
class OrderPlaced:
    order_id: str
    customer_id: str
    items: tuple[OrderedItem, ...]
    total: Decimal
