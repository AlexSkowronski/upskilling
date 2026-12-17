"""PUBLIC API of the ordering module.

Ordering depends on the catalog (to price and reserve items) through ``catalog.api`` only.
It knows nothing about billing: it just publishes ``OrderPlaced``, and billing reacts.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from shop.catalog.api import CatalogApi
from shop.ordering._orders import Order, OrderStatus, OrderStore
from shop.ordering.events import OrderedItem, OrderPlaced
from shop.shared.api import EventBus


@dataclass(frozen=True)
class LineRequest:
    sku: str
    quantity: int


@dataclass(frozen=True)
class OrderSummary:
    order_id: str
    customer_id: str
    total: Decimal
    status: str


class UnknownOrder(Exception):
    pass


class OrderingApi:
    def __init__(self, catalog: CatalogApi, bus: EventBus, new_id: Callable[[], str]) -> None:
        self._catalog = catalog
        self._bus = bus
        self._new_id = new_id
        self._orders = OrderStore()

    def place_order(self, customer_id: str, lines: Sequence[LineRequest]) -> OrderSummary:
        if not lines:
            raise ValueError("An order needs at least one line")
        items: list[OrderedItem] = []
        try:
            for line in lines:
                info = self._catalog.product(line.sku)
                self._catalog.reserve(line.sku, line.quantity)
                items.append(OrderedItem(line.sku, line.quantity, info.unit_price))
        except Exception:
            for item in items:  # undo the reservations already made
                self._catalog.release(item.sku, item.quantity)
            raise

        order = Order(self._new_id(), customer_id, tuple(items))
        self._orders.add(order)
        self._bus.publish(OrderPlaced(order.order_id, customer_id, order.items, order.total))
        return self._summary(order)

    def order(self, order_id: str) -> OrderSummary:
        return self._summary(self._get(order_id))

    def mark_paid(self, order_id: str) -> None:
        self._get(order_id).status = OrderStatus.PAID

    def _get(self, order_id: str) -> Order:
        order = self._orders.get(order_id)
        if order is None:
            raise UnknownOrder(order_id)
        return order

    @staticmethod
    def _summary(order: Order) -> OrderSummary:
        return OrderSummary(order.order_id, order.customer_id, order.total, order.status.value)
