"""Choreography: no one is in charge. Each service reacts to events and publishes new ones.

    OrderSubmitted ─▶ inventory ─▶ StockReserved ─▶ payments ─▶ PaymentSucceeded ─▶ shipping
                                                     │                                 │
                                       PaymentFailed ▼                  ShipmentFailed ▼
                                    inventory releases stock     payments refund + inventory release

What to notice:

* **Loose coupling at runtime.** Inventory has no idea payments or shipping exist.
* **The flow lives nowhere.** To learn what happens after ``PaymentSucceeded``, you have to
  search every service for who subscribes to it. Answering "where is order 42?" means
  rebuilding the story from the event history (see ``trace``).
* **Events get fat.** ``StockReserved`` must carry the customer, amount and postcode, purely
  so that *later* services can do their jobs. That's coupling through the event schema.
* Compensation is spread across services: each must know which failures to react to.
"""

from __future__ import annotations

from dataclasses import dataclass

from order_saga.services import (
    InventoryService,
    Item,
    MessageBus,
    Orders,
    PaymentService,
    ShippingService,
)


@dataclass(frozen=True)
class OrderSubmitted:
    order_id: str
    customer: str
    items: tuple[Item, ...]
    pence: int
    postcode: str


@dataclass(frozen=True)
class StockReserved:
    order_id: str
    customer: str  # carried along only for payments...
    pence: int
    postcode: str  # ...and for shipping


@dataclass(frozen=True)
class StockReservationFailed:
    order_id: str


@dataclass(frozen=True)
class PaymentSucceeded:
    order_id: str
    postcode: str


@dataclass(frozen=True)
class PaymentFailed:
    order_id: str


@dataclass(frozen=True)
class ShipmentScheduled:
    order_id: str


@dataclass(frozen=True)
class ShipmentFailed:
    order_id: str


@dataclass(frozen=True)
class StockReleased:
    order_id: str
    reason: str


@dataclass(frozen=True)
class PaymentRefunded:
    order_id: str


def wire(
    bus: MessageBus,
    orders: Orders,
    inventory: InventoryService,
    payments: PaymentService,
    shipping: ShippingService,
) -> None:
    # --- Inventory's reactions ---
    def on_submitted(e: OrderSubmitted) -> None:
        orders.open(e.order_id)
        if inventory.reserve(e.order_id, e.items):
            bus.publish(StockReserved(e.order_id, e.customer, e.pence, e.postcode))
        else:
            bus.publish(StockReservationFailed(e.order_id))

    def release_after(reason: str):
        def handler(e: PaymentFailed | ShipmentFailed) -> None:
            inventory.release(e.order_id)
            bus.publish(StockReleased(e.order_id, reason))

        return handler

    bus.subscribe(OrderSubmitted, on_submitted)
    bus.subscribe(PaymentFailed, release_after("payment declined"))
    bus.subscribe(ShipmentFailed, release_after("could not ship"))

    # --- Payments' reactions ---
    def on_stock_reserved(e: StockReserved) -> None:
        if payments.charge(e.order_id, e.customer, e.pence):
            bus.publish(PaymentSucceeded(e.order_id, e.postcode))
        else:
            bus.publish(PaymentFailed(e.order_id))

    def on_shipment_failed(e: ShipmentFailed) -> None:
        payments.refund(e.order_id)
        bus.publish(PaymentRefunded(e.order_id))

    bus.subscribe(StockReserved, on_stock_reserved)
    bus.subscribe(ShipmentFailed, on_shipment_failed)

    # --- Shipping's reactions ---
    def on_payment_succeeded(e: PaymentSucceeded) -> None:
        if shipping.schedule(e.order_id, e.postcode):
            bus.publish(ShipmentScheduled(e.order_id))
        else:
            bus.publish(ShipmentFailed(e.order_id))

    bus.subscribe(PaymentSucceeded, on_payment_succeeded)

    # --- The order record's reactions ---
    bus.subscribe(ShipmentScheduled, lambda e: orders.complete(e.order_id))
    bus.subscribe(StockReservationFailed, lambda e: orders.cancel(e.order_id, "out of stock"))
    bus.subscribe(StockReleased, lambda e: orders.cancel(e.order_id, e.reason))


def trace(history: list[object], order_id: str) -> list[str]:
    """'Where is this order?' The only answer is to replay the event history."""
    seen: list[str] = []
    for event in history:
        if getattr(event, "order_id", None) == order_id:
            name = type(event).__name__
            if not seen or seen[-1] != name:  # collapse duplicate deliveries
                seen.append(name)
    return seen
