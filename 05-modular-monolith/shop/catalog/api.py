"""PUBLIC API of the catalog module: the only thing other modules may import from it.

It returns immutable DTOs (``ProductInfo``), never the internal ``Product``. That way, other
modules can't modify catalog data behind its back, and the catalog can restructure its
internals freely as long as this file's contract holds.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from shop.catalog._store import Product, ProductStore


@dataclass(frozen=True)
class ProductInfo:
    sku: str
    name: str
    unit_price: Decimal
    available: int


class UnknownProduct(Exception):
    pass


class OutOfStock(Exception):
    pass


class CatalogApi:
    def __init__(self, store: ProductStore) -> None:
        self._store = store

    def product(self, sku: str) -> ProductInfo:
        p = self._get(sku)
        return ProductInfo(p.sku, p.name, p.unit_price, p.available)

    def reserve(self, sku: str, quantity: int) -> None:
        if quantity <= 0:
            raise ValueError("Quantity must be positive")
        p = self._get(sku)
        if p.available < quantity:
            raise OutOfStock(f"Only {p.available} of {sku} available")
        p.reserved += quantity

    def release(self, sku: str, quantity: int) -> None:
        p = self._get(sku)
        p.reserved = max(0, p.reserved - quantity)

    def _get(self, sku: str) -> Product:
        product = self._store.get(sku)
        if product is None:
            raise UnknownProduct(sku)
        return product


def build_catalog(products: Iterable[tuple[str, str, str, int]]) -> CatalogApi:
    """Factory: ``(sku, name, unit_price, stock)`` tuples in, a ready catalog out."""
    store = ProductStore()
    for sku, name, price, stock in products:
        store.add(Product(sku, name, Decimal(price), stock))
    return CatalogApi(store)
