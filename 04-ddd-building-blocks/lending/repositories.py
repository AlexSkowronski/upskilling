"""Repositories: one per aggregate, loading and saving the *whole* aggregate.

There's a ``MemberRepository`` but no ``LoanRepository``: loans are only reached through
their ``Member``, otherwise code could change a loan without the member's rules being checked.

**Optimistic concurrency:** each aggregate carries a ``version``. ``save`` refuses to
overwrite a newer version, so two requests that loaded the same member can't silently
overwrite each other's changes. The loser gets ``ConcurrencyError`` and retries.
"""

from __future__ import annotations

import copy
from collections.abc import Callable

from lending.model import AggregateRoot, HoldQueue, Member
from lending.value_objects import Isbn, MemberId


class NotFound(Exception):
    pass


class ConcurrencyError(Exception):
    pass


class InMemoryRepository[K, A: AggregateRoot]:
    def __init__(self, key: Callable[[A], K]) -> None:
        self._key = key
        self._items: dict[K, A] = {}

    def add(self, aggregate: A) -> None:
        key = self._key(aggregate)
        if key in self._items:
            raise ValueError(f"{key} already exists")
        self._items[key] = self._snapshot(aggregate)

    def get(self, key: K) -> A:
        if key not in self._items:
            raise NotFound(str(key))
        return copy.deepcopy(self._items[key])

    def find(self, key: K) -> A | None:
        return self.get(key) if key in self._items else None

    def save(self, aggregate: A) -> None:
        key = self._key(aggregate)
        stored = self._items.get(key)
        if stored is None:
            raise NotFound(str(key))
        if stored.version != aggregate.version:
            raise ConcurrencyError(
                f"{key} changed since it was loaded (v{aggregate.version} vs v{stored.version})"
            )
        aggregate.version += 1
        self._items[key] = self._snapshot(aggregate)

    @staticmethod
    def _snapshot(aggregate: A) -> A:
        stored = copy.deepcopy(aggregate)
        stored._events = []  # events belong to this unit of work, not to storage
        return stored


def member_repository() -> InMemoryRepository[MemberId, Member]:
    return InMemoryRepository(lambda m: m.member_id)


def hold_queue_repository() -> InMemoryRepository[Isbn, HoldQueue]:
    return InMemoryRepository(lambda q: q.isbn)
