"""Composition root: builds each module and wires their events together.

``InvoicePaid → ordering.mark_paid`` is wired here, not inside ordering. If ordering
subscribed to billing's events itself, ordering would depend on billing *and* billing on
ordering: a cycle. The root is allowed to know every module; the modules only know what
the rules in ``architecture.py`` allow.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from shop.billing.api import BillingApi
from shop.billing.events import InvoicePaid
from shop.catalog.api import CatalogApi, build_catalog
from shop.ordering.api import OrderingApi
from shop.ordering.events import OrderPlaced
from shop.shared.api import EventBus


@dataclass
class Shop:
    catalog: CatalogApi
    ordering: OrderingApi
    billing: BillingApi
    bus: EventBus


def build_shop(
    products: Iterable[tuple[str, str, str, int]],
    new_id: Callable[[], str] | None = None,
) -> Shop:
    counter = itertools.count(1)
    new_id = new_id or (lambda: f"ID{next(counter)}")

    bus = EventBus()
    catalog = build_catalog(products)
    ordering = OrderingApi(catalog, bus, new_id)
    billing = BillingApi(bus, new_id)

    bus.subscribe(OrderPlaced, billing.on_order_placed)
    bus.subscribe(InvoicePaid, lambda event: ordering.mark_paid(event.order_id))
    return Shop(catalog, ordering, billing, bus)
