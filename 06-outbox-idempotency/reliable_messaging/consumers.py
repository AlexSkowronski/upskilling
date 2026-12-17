"""AFTER, consumer side: idempotent consumers.

With at-least-once delivery, every consumer will eventually see a message twice. There are
two ways to make that harmless:

1. **Naturally idempotent handlers.** "Set the order summary to X" (an upsert) gives the same
   result however many times it runs. Prefer this whenever the operation allows it.

2. **Deduplication by message id.** "Add 25 loyalty points" is *not* naturally idempotent.
   ``IdempotentConsumer`` records each message id in ``processed_messages`` **in the same
   transaction** as the handler's own changes:
   * if the id is already there, it's a duplicate, so skip it;
   * if the handler fails, the marker rolls back with everything else, so the redelivered
     message is processed properly next time.

   Recording the marker in a *separate* transaction would bring back the dual-write problem
   from ``naive.py``, just on the consumer side.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from reliable_messaging.infra import Message

type Handler = Callable[[sqlite3.Connection, Message], None]


class IdempotentConsumer:
    def __init__(self, name: str, conn: sqlite3.Connection, handler: Handler) -> None:
        self.name = name
        self._conn = conn
        self._handler = handler
        self.duplicates_skipped = 0

    def __call__(self, message: Message) -> None:
        with self._conn:
            try:
                self._conn.execute(
                    "INSERT INTO processed_messages (consumer, message_id) VALUES (?, ?)",
                    (self.name, message.message_id),
                )
            except sqlite3.IntegrityError:
                self.duplicates_skipped += 1
                return
            self._handler(self._conn, message)  # if this raises, the marker rolls back too


def naive_consumer(conn: sqlite3.Connection, handler: Handler) -> Callable[[Message], None]:
    """No deduplication: each delivery applies the handler again."""

    def consume(message: Message) -> None:
        with conn:
            handler(conn, message)

    return consume


# --- Example handlers --------------------------------------------------------------------


def award_loyalty_points(conn: sqlite3.Connection, message: Message) -> None:
    """NOT naturally idempotent: running twice awards points twice."""
    points = message.payload["total_pence"] // 100  # 1 point per whole pound
    conn.execute(
        "INSERT INTO loyalty_points (customer_id, points) VALUES (?, ?) "
        "ON CONFLICT (customer_id) DO UPDATE SET points = points + excluded.points",
        (message.payload["customer_id"], points),
    )


def upsert_order_summary(conn: sqlite3.Connection, message: Message) -> None:
    """Naturally idempotent: the second run writes the same values again."""
    p = message.payload
    conn.execute(
        "INSERT INTO order_summaries (order_id, customer_id, total_pence) VALUES (?, ?, ?) "
        "ON CONFLICT (order_id) DO UPDATE SET total_pence = excluded.total_pence",
        (p["order_id"], p["customer_id"], p["total_pence"]),
    )


def points_for(conn: sqlite3.Connection, customer_id: str) -> int:
    row = conn.execute(
        "SELECT points FROM loyalty_points WHERE customer_id = ?", (customer_id,)
    ).fetchone()
    return row[0] if row else 0
