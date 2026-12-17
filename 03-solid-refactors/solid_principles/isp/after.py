"""AFTER: small, role-shaped interfaces; each client asks only for what it uses.

``typing.Protocol`` makes this cheap in Python. The *same* ``InMemoryDocumentStore``
satisfies every protocol below without inheriting from any of them (structural typing),
so splitting the interface costs the implementation nothing.

* ``ReportWidget`` needs ``DocumentLister`` and ``DocumentReader``, so a read-only replica,
  a cache, or a three-line test fake will do.
* ``VersionRestorer`` needs ``Versioned`` and nothing about sharing.

The interfaces are shaped by **what clients need**, not by what the implementation can do.
"""

from __future__ import annotations

from typing import Protocol

from solid_principles.isp.before import InMemoryDocumentStore


class DocumentReader(Protocol):
    def read(self, doc_id: str) -> str: ...


class DocumentLister(Protocol):
    def list_ids(self, prefix: str = "") -> list[str]: ...


class DocumentWriter(Protocol):
    def write(self, doc_id: str, content: str) -> None: ...


class Versioned(Protocol):
    def versions(self, doc_id: str) -> list[int]: ...

    def restore(self, doc_id: str, version: int) -> None: ...


class ReadableCatalog(DocumentReader, DocumentLister, Protocol):
    """Protocols compose: a role that needs two small capabilities."""


class ReportWidget:
    def __init__(self, store: ReadableCatalog) -> None:
        self._store = store

    def render(self) -> str:
        ids = self._store.list_ids("reports/")
        if not ids:
            return "No reports yet"
        latest = self._store.read(ids[-1])
        return f"Latest ({ids[-1]}):\n{latest}\n\nAlso: {', '.join(ids[:-1]) or 'none'}"


class VersionRestorer:
    """Undo the last edit of a document. Depends only on versioning."""

    def __init__(self, store: Versioned) -> None:
        self._store = store

    def undo_last_edit(self, doc_id: str) -> int:
        versions = self._store.versions(doc_id)
        if len(versions) < 2:
            raise ValueError(f"{doc_id} has no earlier version")
        self._store.restore(doc_id, versions[-2])
        return versions[-2]


__all__ = [
    "DocumentLister",
    "DocumentReader",
    "DocumentWriter",
    "InMemoryDocumentStore",
    "ReadableCatalog",
    "ReportWidget",
    "VersionRestorer",
    "Versioned",
]
