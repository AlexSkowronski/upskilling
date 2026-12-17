"""Orchestration: one component, the saga orchestrator, runs the flow.

The orchestrator holds the steps in one list. For each order it keeps a ``SagaState`` that
records which steps have completed. It sends a **command** to each service in turn, and
services just do as they're told and reply ``StepSucceeded``, ``StepFailed`` or ``Compensated``.

On a failure, it runs the compensations for the completed steps **in reverse order**, waits
for each to be confirmed, and only then marks the order cancelled.

What to notice, compared with choreography:

* **The whole flow is in ``STEPS``.** Adding a step (say, fraud check before payment) is a
  one-line change here, not a change to three services' subscriptions.
* **"Where is order 42?"** is a lookup: ``where_is(order_id)``.
* **Services are simpler and don't know about each other**, but the orchestrator is a
  central component that must be kept running and kept from absorbing business logic that
  belongs inside the services.
* Duplicate replies are harmless: a step is only recorded once, and failures are only acted
  on while the saga is still running.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from order_saga.services import (
    InventoryService,
    Item,
    MessageBus,
    Orders,
    PaymentService,
    ShippingService,
)

# --- Commands (orchestrator → service) and replies (service → orchestrator) --------------


@dataclass(frozen=True)
class Command:
    order_id: str
    step: str


@dataclass(frozen=True)
class Execute(Command):
    pass


@dataclass(frozen=True)
class Compensate(Command):
    pass


@dataclass(frozen=True)
class StepSucceeded:
    order_id: str
    step: str


@dataclass(frozen=True)
class StepFailed:
    order_id: str
    step: str
    reason: str


@dataclass(frozen=True)
class Compensated:
    order_id: str
    step: str


# --- Saga state ---------------------------------------------------------------------------


class SagaStatus(StrEnum):
    RUNNING = "running"
    COMPENSATING = "compensating"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass
class SagaState:
    order_id: str
    customer: str
    items: tuple[Item, ...]
    pence: int
    postcode: str
    status: SagaStatus = SagaStatus.RUNNING
    completed: list[str] = field(default_factory=list)
    awaiting_compensation: set[str] = field(default_factory=set)
    failure: str | None = None
    log: list[str] = field(default_factory=list)


STEPS: list[tuple[str, bool]] = [
    # (step name, has a compensation)
    ("reserve_stock", True),
    ("charge_payment", True),
    ("schedule_shipment", False),  # the last step: nothing after it can fail
]


class OrderSaga:
    def __init__(self, bus: MessageBus, orders: Orders) -> None:
        self._bus = bus
        self._orders = orders
        self.sagas: dict[str, SagaState] = {}
        bus.subscribe(StepSucceeded, self._on_succeeded)
        bus.subscribe(StepFailed, self._on_failed)
        bus.subscribe(Compensated, self._on_compensated)

    def start(self, order_id: str, customer: str, items: tuple[Item, ...], pence: int,
              postcode: str) -> None:
        if order_id in self.sagas:
            return
        self._orders.open(order_id)
        state = SagaState(order_id, customer, items, pence, postcode)
        self.sagas[order_id] = state
        self._send_next(state)

    def where_is(self, order_id: str) -> SagaState:
        return self.sagas[order_id]

    def _send_next(self, state: SagaState) -> None:
        step = STEPS[len(state.completed)][0]
        state.log.append(f"→ {step}")
        self._bus.publish(Execute(state.order_id, step))

    def _on_succeeded(self, reply: StepSucceeded) -> None:
        state = self.sagas[reply.order_id]
        if state.status is not SagaStatus.RUNNING or reply.step in state.completed:
            return  # duplicate or late reply
        state.completed.append(reply.step)
        state.log.append(f"✓ {reply.step}")
        if len(state.completed) == len(STEPS):
            state.status = SagaStatus.COMPLETED
            self._orders.complete(state.order_id)
        else:
            self._send_next(state)

    def _on_failed(self, reply: StepFailed) -> None:
        state = self.sagas[reply.order_id]
        if state.status is not SagaStatus.RUNNING:
            return
        state.status, state.failure = SagaStatus.COMPENSATING, reply.reason
        state.log.append(f"✗ {reply.step}: {reply.reason}")
        to_undo = [s for s, compensable in STEPS if compensable and s in state.completed]
        if not to_undo:
            self._finish_cancel(state)
            return
        for step in reversed(to_undo):
            state.awaiting_compensation.add(step)
            state.log.append(f"↩ {step}")
            self._bus.publish(Compensate(state.order_id, step))

    def _on_compensated(self, reply: Compensated) -> None:
        state = self.sagas[reply.order_id]
        if reply.step not in state.awaiting_compensation:
            return
        state.awaiting_compensation.discard(reply.step)
        state.log.append(f"✓ undone {reply.step}")
        if not state.awaiting_compensation:
            self._finish_cancel(state)

    def _finish_cancel(self, state: SagaState) -> None:
        state.status = SagaStatus.CANCELLED
        self._orders.cancel(state.order_id, state.failure or "unknown")


def wire_services(
    bus: MessageBus,
    saga: OrderSaga,
    inventory: InventoryService,
    payments: PaymentService,
    shipping: ShippingService,
) -> None:
    """Services handle commands and reply. They read the details they need from the saga
    state, standing in for data the orchestrator would include in each command."""

    def on_execute(cmd: Execute) -> None:
        s = saga.where_is(cmd.order_id)
        ok, reason = {
            "reserve_stock": lambda: (inventory.reserve(s.order_id, s.items), "out of stock"),
            "charge_payment": lambda: (payments.charge(s.order_id, s.customer, s.pence),
                                       "payment declined"),
            "schedule_shipment": lambda: (shipping.schedule(s.order_id, s.postcode),
                                          "could not ship"),
        }[cmd.step]()
        bus.publish(StepSucceeded(cmd.order_id, cmd.step) if ok
                    else StepFailed(cmd.order_id, cmd.step, reason))

    def on_compensate(cmd: Compensate) -> None:
        {"reserve_stock": inventory.release, "charge_payment": payments.refund}[cmd.step](
            cmd.order_id
        )
        bus.publish(Compensated(cmd.order_id, cmd.step))

    bus.subscribe(Execute, on_execute)
    bus.subscribe(Compensate, on_compensate)
