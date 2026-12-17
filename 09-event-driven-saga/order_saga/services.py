"""The participants: three independent services plus the order record, and a message bus.

Each service owns its own data and offers an action and a *compensating* action:

| Service    | Action       | Compensation |
| ---------- | ------------ | ------------ |
| Inventory  | ``reserve``  | ``release``  |
| Payments   | ``charge``   | ``refund``   |
| Shipping   | ``schedule`` | (last step: nothing after it can fail) |

There's no transaction across services, so a failure at step 3 can't "roll back" steps 1
and 2. They have to be *undone* by running their compensations. That's a saga.

Every operation is **idempotent** (keyed by ``order_id``), because the bus may deliver a
message more than once.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


@dataclass(frozen=True)
class Item:
    sku: str
    quantity: int


class InventoryService:
    def __init__(self, stock: dict[str, int]) -> None:
        self.stock = dict(stock)
        self.reservations: dict[str, tuple[Item, ...]] = {}
        self._released: set[str] = set()  # a "tombstone" per order
        self.log: list[str] = []

    def reserve(self, order_id: str, items: tuple[Item, ...]) -> bool:
        if order_id in self.reservations:
            return True  # duplicate message: already done
        if order_id in self._released:
            # A late duplicate of the original request, arriving after compensation.
            # Without this tombstone it would quietly reserve the stock again.
            return False
        if any(self.stock.get(i.sku, 0) < i.quantity for i in items):
            self.log.append(f"reserve {order_id}: out of stock")
            return False
        for i in items:
            self.stock[i.sku] -= i.quantity
        self.reservations[order_id] = items
        self.log.append(f"reserve {order_id}")
        return True

    def release(self, order_id: str) -> None:
        self._released.add(order_id)
        items = self.reservations.pop(order_id, None)
        if items is None:
            return  # nothing reserved, or already released
        for i in items:
            self.stock[i.sku] += i.quantity
        self.log.append(f"release {order_id}")


class PaymentService:
    def __init__(self, declining: set[str] | None = None) -> None:
        self.declining = declining or set()
        self.charges: dict[str, int] = {}
        self.refunded: set[str] = set()
        self.log: list[str] = []

    def charge(self, order_id: str, customer: str, pence: int) -> bool:
        if order_id in self.charges:
            return True
        if customer in self.declining:
            self.log.append(f"charge {order_id}: declined")
            return False
        self.charges[order_id] = pence
        self.log.append(f"charge {order_id} {pence}")
        return True

    def refund(self, order_id: str) -> None:
        if order_id in self.charges and order_id not in self.refunded:
            self.refunded.add(order_id)
            self.log.append(f"refund {order_id}")

    def net_taken(self) -> int:
        return sum(p for o, p in self.charges.items() if o not in self.refunded)


class ShippingService:
    def __init__(self, unserviceable_postcodes: set[str] | None = None) -> None:
        self.unserviceable = unserviceable_postcodes or set()
        self.shipments: set[str] = set()
        self.log: list[str] = []

    def schedule(self, order_id: str, postcode: str) -> bool:
        if order_id in self.shipments:
            return True
        if postcode.split()[0] in self.unserviceable:
            self.log.append(f"schedule {order_id}: no courier for {postcode}")
            return False
        self.shipments.add(order_id)
        self.log.append(f"schedule {order_id}")
        return True


class OrderStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass
class OrderRecord:
    status: OrderStatus = OrderStatus.PENDING
    reason: str | None = None


class Orders:
    def __init__(self) -> None:
        self.records: dict[str, OrderRecord] = {}

    def open(self, order_id: str) -> None:
        self.records.setdefault(order_id, OrderRecord())

    def complete(self, order_id: str) -> None:
        record = self.records[order_id]
        if record.status is OrderStatus.PENDING:
            record.status = OrderStatus.COMPLETED

    def cancel(self, order_id: str, reason: str) -> None:
        record = self.records[order_id]
        if record.status is OrderStatus.PENDING:
            record.status, record.reason = OrderStatus.CANCELLED, reason


# --- The bus -----------------------------------------------------------------------------


@dataclass
class MessageBus:
    """Queue-based, so handlers run *after* the publisher returns, as with a real broker.

    ``duplicate_delivery=True`` delivers every message twice, to show that the flow still
    ends up correct under at-least-once delivery.
    """

    duplicate_delivery: bool = False
    history: list[Any] = field(default_factory=list)
    _queue: deque[Any] = field(default_factory=deque)
    _handlers: dict[type, list[Callable[[Any], None]]] = field(
        default_factory=lambda: defaultdict(list)
    )

    def subscribe[M](self, message_type: type[M], handler: Callable[[M], None]) -> None:
        self._handlers[message_type].append(handler)

    def publish(self, message: object) -> None:
        self._queue.append(message)
        if self.duplicate_delivery:
            self._queue.append(message)

    def run_until_idle(self, max_messages: int = 10_000) -> None:
        for _ in range(max_messages):
            if not self._queue:
                return
            message = self._queue.popleft()
            self.history.append(message)
            for handler in self._handlers[type(message)]:
                handler(message)
        raise RuntimeError("Message loop did not settle; is there an event cycle?")
