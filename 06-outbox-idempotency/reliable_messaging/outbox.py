"""AFTER, producer side: the transactional outbox.

Don't publish from the request at all. Instead, write the message into an ``outbox`` table
**in the same database transaction** as the order. Both rows commit together or neither
does, so the dual-write problem disappears: there's only one write.

A separate **relay** then reads pending outbox rows and publishes them. If the relay crashes
after publishing but before marking a row as published, it publishes that row again on the
next run. So delivery is **at least once**: never lost, but sometimes duplicated. That's
why the consumer side must be idempotent (see ``consumers.py``).

Relay details worth noticing:

* Rows are published in ``seq`` order, and a failure **stops the batch**, so later messages
  never overtake an earlier one that is stuck.
* After ``max_attempts`` failures a row is marked ``dead`` (a dead-letter state) so one
  poison message can't block the outbox forever. Someone then investigates it.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass

from reliable_messaging.infra import (
    BrokerUnavailable,
    Checkpoint,
    InMemoryBroker,
    Message,
    no_faults,
)


class OrderService:
    def __init__(self, conn: sqlite3.Connection, checkpoint: Checkpoint = no_faults) -> None:
        self._conn = conn
        self._checkpoint = checkpoint

    def place_order(self, order_id: str, customer: str, pence: int) -> str:
        message_id = uuid.uuid4().hex
        payload = {"order_id": order_id, "customer_id": customer, "total_pence": pence}
        with self._conn:  # ONE transaction: the order and its message, together
            self._conn.execute("INSERT INTO orders VALUES (?, ?, ?)", (order_id, customer, pence))
            self._checkpoint("before_outbox_write")
            self._conn.execute(
                "INSERT INTO outbox (message_id, topic, payload) VALUES (?, ?, ?)",
                (message_id, "orders.placed", json.dumps(payload)),
            )
        return message_id


@dataclass
class RelayReport:
    published: int = 0
    failed: int = 0
    dead: int = 0


class OutboxRelay:
    def __init__(
        self,
        conn: sqlite3.Connection,
        broker: InMemoryBroker,
        max_attempts: int = 5,
        checkpoint: Checkpoint = no_faults,
    ) -> None:
        self._conn = conn
        self._broker = broker
        self._max_attempts = max_attempts
        self._checkpoint = checkpoint

    def run_once(self, batch_size: int = 100) -> RelayReport:
        report = RelayReport()
        rows = self._conn.execute(
            "SELECT seq, message_id, topic, payload, attempts FROM outbox "
            "WHERE status = 'pending' ORDER BY seq LIMIT ?",
            (batch_size,),
        ).fetchall()

        for seq, message_id, topic, payload, attempts in rows:
            try:
                self._broker.publish(Message(message_id, topic, json.loads(payload)))
            except BrokerUnavailable as exc:
                dead = attempts + 1 >= self._max_attempts
                with self._conn:
                    self._conn.execute(
                        "UPDATE outbox SET attempts = attempts + 1, last_error = ?, status = ? "
                        "WHERE seq = ?",
                        (str(exc), "dead" if dead else "pending", seq),
                    )
                report.dead += dead
                report.failed += not dead
                break  # preserve order: don't publish later messages past a stuck one

            self._checkpoint("after_publish_before_mark")
            with self._conn:
                self._conn.execute("UPDATE outbox SET status = 'published' WHERE seq = ?", (seq,))
            report.published += 1
        return report

    def pending_count(self) -> int:
        query = "SELECT COUNT(*) FROM outbox WHERE status = 'pending'"
        return self._conn.execute(query).fetchone()[0]
