"""An in-process event bus shared by all modules.

Modules talk to each other in two ways only: by calling another module's public ``api``, or
by reacting to its public ``events``. Inside one process this bus is a dict of handlers. If
a module is ever split out into its own service, the bus is what gets replaced by a real
message broker, and the modules barely notice.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Any


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[type, list[Callable[[Any], None]]] = defaultdict(list)
        self.published: list[object] = []

    def subscribe[E](self, event_type: type[E], handler: Callable[[E], None]) -> None:
        self._handlers[event_type].append(handler)

    def publish(self, event: object) -> None:
        self.published.append(event)
        for handler in self._handlers[type(event)]:
            handler(event)
