"""BEFORE: one fat interface that every client must depend on.

``DocumentStore`` has eight abstract methods. ``ReportWidget`` only ever *reads*, but it
depends on the whole interface, so:

* any change to sharing or versioning is, on paper, a change to what the widget depends on;
* a test fake for the widget must implement all eight methods (see
  ``StubStoreForWidget`` in the tests, where seven of them are just ``raise NotImplementedError``);
* a read-only replica or a cache can't be used, because it can't honestly implement ``delete``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class DocumentStore(ABC):
    @abstractmethod
    def read(self, doc_id: str) -> str: ...

    @abstractmethod
    def write(self, doc_id: str, content: str) -> None: ...

    @abstractmethod
    def delete(self, doc_id: str) -> None: ...

    @abstractmethod
    def list_ids(self, prefix: str = "") -> list[str]: ...

    @abstractmethod
    def versions(self, doc_id: str) -> list[int]: ...

    @abstractmethod
    def restore(self, doc_id: str, version: int) -> None: ...

    @abstractmethod
    def share(self, doc_id: str, user: str) -> None: ...

    @abstractmethod
    def shared_with(self, doc_id: str) -> set[str]: ...


class InMemoryDocumentStore(DocumentStore):
    def __init__(self) -> None:
        self._docs: dict[str, list[str]] = {}  # doc_id -> every version's content
        self._shares: dict[str, set[str]] = {}

    def read(self, doc_id: str) -> str:
        return self._docs[doc_id][-1]

    def write(self, doc_id: str, content: str) -> None:
        self._docs.setdefault(doc_id, []).append(content)

    def delete(self, doc_id: str) -> None:
        self._docs.pop(doc_id, None)
        self._shares.pop(doc_id, None)

    def list_ids(self, prefix: str = "") -> list[str]:
        return sorted(d for d in self._docs if d.startswith(prefix))

    def versions(self, doc_id: str) -> list[int]:
        return list(range(1, len(self._docs[doc_id]) + 1))

    def restore(self, doc_id: str, version: int) -> None:
        self.write(doc_id, self._docs[doc_id][version - 1])

    def share(self, doc_id: str, user: str) -> None:
        self._shares.setdefault(doc_id, set()).add(user)

    def shared_with(self, doc_id: str) -> set[str]:
        return set(self._shares.get(doc_id, set()))


class ReportWidget:
    """Shows the latest report and a list of others. Needs reading only, but asks for it all."""

    def __init__(self, store: DocumentStore) -> None:
        self._store = store

    def render(self) -> str:
        ids = self._store.list_ids("reports/")
        if not ids:
            return "No reports yet"
        latest = self._store.read(ids[-1])
        return f"Latest ({ids[-1]}):\n{latest}\n\nAlso: {', '.join(ids[:-1]) or 'none'}"
