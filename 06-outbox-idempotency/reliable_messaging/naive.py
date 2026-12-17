"""BEFORE: the dual-write problem.

Placing an order needs two writes: the order row (database) and an ``orders.placed`` message
(broker). They're different systems, so there's no single transaction across both. Whichever
order you do them in, a crash in between leaves the two out of sync:

* **Commit, then publish:** crash in between → the order exists but nobody hears about it
  (no confirmation email, no loyalty points, no shipping). A **lost event**.
* **Publish, then commit:** crash in between → everyone hears about an order that was
  rolled back and doesn't exist. A **ghost event**.

Retrying doesn't fix either one: by the time you know something failed, you don't know
which half succeeded.
"""

from __future__ import annotations

import sqlite3
import uuid

from reliable_messaging.infra import Checkpoint, InMemoryBroker, Message, no_faults


class NaiveOrderService:
    def __init__(
        self, conn: sqlite3.Connection, broker: InMemoryBroker, checkpoint: Checkpoint = no_faults
    ) -> None:
        self._conn = conn
        self._broker = broker
        self._checkpoint = checkpoint

    def place_order_commit_then_publish(self, order_id: str, customer: str, pence: int) -> None:
        with self._conn:
            self._conn.execute("INSERT INTO orders VALUES (?, ?, ?)", (order_id, customer, pence))
        self._checkpoint("after_commit")
        self._broker.publish(_placed(order_id, customer, pence))

    def place_order_publish_then_commit(self, order_id: str, customer: str, pence: int) -> None:
        with self._conn:
            self._conn.execute("INSERT INTO orders VALUES (?, ?, ?)", (order_id, customer, pence))
            self._broker.publish(_placed(order_id, customer, pence))
            self._checkpoint("after_publish")  # a crash here rolls back the insert


def _placed(order_id: str, customer: str, pence: int) -> Message:
    payload = {"order_id": order_id, "customer_id": customer, "total_pence": pence}
    return Message(uuid.uuid4().hex, "orders.placed", payload)
