"""Test infrastructure: a SQLite database, a fake message broker, and fault injection.

* The database is real SQLite (in memory), so transactions really commit and roll back.
* ``InMemoryBroker`` behaves like a real one in the ways that matter: it can be down, and
  each subscriber has its own queue. If a handler raises, the message stays at the head of
  that queue and is redelivered next time (at-least-once delivery).
* ``crash_at("name")`` makes the code raise ``Crash`` at a named checkpoint, simulating the
  process dying at that exact moment. That's how the tests reproduce failures that happen
  once in a million requests in production.
"""

from __future__ import annotations

import sqlite3
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

SCHEMA = """
CREATE TABLE orders (
    order_id    TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    total_pence INTEGER NOT NULL
);
CREATE TABLE outbox (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,  -- publish order
    message_id TEXT NOT NULL UNIQUE,
    topic      TEXT NOT NULL,
    payload    TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'pending',    -- pending | published | dead
    attempts   INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);
-- Consumer side. In a real system these live in the *consumer's* own database.
CREATE TABLE processed_messages (
    consumer   TEXT NOT NULL,
    message_id TEXT NOT NULL,
    PRIMARY KEY (consumer, message_id)
);
CREATE TABLE loyalty_points (customer_id TEXT PRIMARY KEY, points INTEGER NOT NULL);
CREATE TABLE order_summaries (
    order_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, total_pence INTEGER NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA)
    return conn


# --- Fault injection -----------------------------------------------------------------------


class Crash(Exception):
    """Stands in for the process dying (OOM kill, deploy, power cut) at a checkpoint."""


type Checkpoint = Callable[[str], None]


def no_faults(_: str) -> None:
    return None


def crash_at(name: str) -> Checkpoint:
    def checkpoint(reached: str) -> None:
        if reached == name:
            raise Crash(name)

    return checkpoint


# --- Broker ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Message:
    message_id: str
    topic: str
    payload: dict[str, Any]


class BrokerUnavailable(Exception):
    pass


class InMemoryBroker:
    def __init__(self) -> None:
        self.available = True
        self.published: list[Message] = []
        self._subscriptions: dict[str, list[tuple[Callable[[Message], None], deque[Message]]]] = {}

    def subscribe(self, topic: str, handler: Callable[[Message], None]) -> None:
        self._subscriptions.setdefault(topic, []).append((handler, deque()))

    def publish(self, message: Message) -> None:
        if not self.available:
            raise BrokerUnavailable("broker is down")
        self.published.append(message)
        for _, queue in self._subscriptions.get(message.topic, []):
            queue.append(message)

    def deliver(self) -> int:
        """Deliver queued messages. A failing handler leaves its message queued for retry."""
        delivered = 0
        for subscriptions in self._subscriptions.values():
            for handler, queue in subscriptions:
                while queue:
                    try:
                        handler(queue[0])
                    except Exception:
                        break  # stays at the head of the queue: redelivered next time
                    queue.popleft()
                    delivered += 1
        return delivered
