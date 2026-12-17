"""The same four scenarios, run through choreography AND orchestration, with and without
duplicate message delivery. Both styles must reach the same end state every time."""

from dataclasses import dataclass

import pytest
from order_saga import choreography, orchestration
from order_saga.services import (
    InventoryService,
    Item,
    MessageBus,
    Orders,
    OrderStatus,
    PaymentService,
    ShippingService,
)

ITEMS = (Item("KB-1", 2), Item("MS-1", 1))


@dataclass
class World:
    style: str
    bus: MessageBus
    orders: Orders
    inventory: InventoryService
    payments: PaymentService
    shipping: ShippingService
    saga: orchestration.OrderSaga | None = None

    def submit(self, order_id="O1", customer="ada", pence=11948, postcode="M1 1AA", items=ITEMS):
        if self.style == "choreography":
            self.bus.publish(
                choreography.OrderSubmitted(order_id, customer, items, pence, postcode)
            )
        else:
            self.saga.start(order_id, customer, items, pence, postcode)
        self.bus.run_until_idle()
        return self.orders.records[order_id]


@pytest.fixture(params=[
    ("choreography", False), ("choreography", True),
    ("orchestration", False), ("orchestration", True),
], ids=["choreo", "choreo-dupes", "orch", "orch-dupes"])
def world(request) -> World:
    style, dupes = request.param
    w = World(style, MessageBus(duplicate_delivery=dupes), Orders(),
              InventoryService({"KB-1": 10, "MS-1": 5}),
              PaymentService(declining={"bob"}), ShippingService(unserviceable_postcodes={"ZE1"}))
    if style == "choreography":
        choreography.wire(w.bus, w.orders, w.inventory, w.payments, w.shipping)
    else:
        w.saga = orchestration.OrderSaga(w.bus, w.orders)
        orchestration.wire_services(w.bus, w.saga, w.inventory, w.payments, w.shipping)
    return w


def test_happy_path(world):
    record = world.submit()
    assert record.status is OrderStatus.COMPLETED
    assert world.inventory.stock == {"KB-1": 8, "MS-1": 4}
    assert world.payments.net_taken() == 11948
    assert world.shipping.shipments == {"O1"}


def test_out_of_stock_cancels_without_charging(world):
    record = world.submit(items=(Item("MS-1", 99),))
    assert (record.status, record.reason) == (OrderStatus.CANCELLED, "out of stock")
    assert world.payments.charges == {}


def test_declined_payment_releases_the_stock(world):
    record = world.submit(customer="bob")
    assert (record.status, record.reason) == (OrderStatus.CANCELLED, "payment declined")
    assert world.inventory.stock == {"KB-1": 10, "MS-1": 5}  # compensated
    assert world.shipping.shipments == set()


def test_shipping_failure_refunds_and_releases(world):
    record = world.submit(postcode="ZE1 0AA")
    assert (record.status, record.reason) == (OrderStatus.CANCELLED, "could not ship")
    assert world.payments.net_taken() == 0  # charged, then refunded
    assert world.payments.refunded == {"O1"}
    assert world.inventory.stock == {"KB-1": 10, "MS-1": 5}


def test_many_orders_interleave_correctly(world):
    statuses = [
        world.submit("O1").status,
        world.submit("O2", customer="bob").status,
        world.submit("O3", postcode="ZE1 9ZZ").status,
        world.submit("O4").status,
    ]
    assert statuses == [OrderStatus.COMPLETED, OrderStatus.CANCELLED,
                        OrderStatus.CANCELLED, OrderStatus.COMPLETED]
    assert world.inventory.stock == {"KB-1": 6, "MS-1": 3}
    assert world.payments.net_taken() == 2 * 11948


# --- Visibility: "where is order O1, and how did it get there?" ---------------------------


def test_choreography_needs_the_event_history_to_explain_an_order():
    bus, orders = MessageBus(), Orders()
    choreography.wire(bus, orders, InventoryService({"KB-1": 5, "MS-1": 5}),
                      PaymentService(), ShippingService({"ZE1"}))
    bus.publish(choreography.OrderSubmitted("O1", "ada", ITEMS, 100, "ZE1 0AA"))
    bus.run_until_idle()
    assert choreography.trace(bus.history, "O1") == [
        "OrderSubmitted", "StockReserved", "PaymentSucceeded", "ShipmentFailed",
        "StockReleased", "PaymentRefunded",
    ]


def test_orchestration_can_just_be_asked():
    bus, orders = MessageBus(), Orders()
    saga = orchestration.OrderSaga(bus, orders)
    orchestration.wire_services(bus, saga, InventoryService({"KB-1": 5, "MS-1": 5}),
                                PaymentService(), ShippingService({"ZE1"}))
    saga.start("O1", "ada", ITEMS, 100, "ZE1 0AA")
    bus.run_until_idle()

    state = saga.where_is("O1")
    assert state.status is orchestration.SagaStatus.CANCELLED
    assert state.log == [
        "→ reserve_stock", "✓ reserve_stock",
        "→ charge_payment", "✓ charge_payment",
        "→ schedule_shipment", "✗ schedule_shipment: could not ship",
        "↩ charge_payment", "↩ reserve_stock",  # compensations, in reverse order
        "✓ undone charge_payment", "✓ undone reserve_stock",
    ]


def test_a_late_duplicate_after_compensation_does_not_reserve_again():
    inventory = InventoryService({"KB-1": 5})
    assert inventory.reserve("O1", (Item("KB-1", 2),))
    inventory.release("O1")
    assert not inventory.reserve("O1", (Item("KB-1", 2),))  # the tombstone stops it
    assert inventory.stock == {"KB-1": 5}
