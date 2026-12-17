"""PRIVATE to the catalog module (note the leading underscore).

The mutable ``Product`` record and its storage. Other modules never see these; they get
immutable ``ProductInfo`` snapshots from ``catalog.api`` instead. In a real system this
module would own its own database tables, and no other module would query them.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass
class Product:
    sku: str
    name: str
    unit_price: Decimal
    stock: int
    reserved: int = 0

    @property
    def available(self) -> int:
        return self.stock - self.reserved


class ProductStore:
    def __init__(self) -> None:
        self._products: dict[str, Product] = {}

    def add(self, product: Product) -> None:
        self._products[product.sku] = product

    def get(self, sku: str) -> Product | None:
        return self._products.get(sku)
