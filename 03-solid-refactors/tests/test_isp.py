import pytest
from solid_principles.isp import after, before


class StubStoreForWidget(before.DocumentStore):
    """What the fat interface forces on a simple test: eight methods to use two."""

    def __init__(self, docs: dict[str, str]) -> None:
        self.docs = docs

    def read(self, doc_id):
        return self.docs[doc_id]

    def list_ids(self, prefix=""):
        return sorted(d for d in self.docs if d.startswith(prefix))

    def write(self, doc_id, content):
        raise NotImplementedError

    def delete(self, doc_id):
        raise NotImplementedError

    def versions(self, doc_id):
        raise NotImplementedError

    def restore(self, doc_id, version):
        raise NotImplementedError

    def share(self, doc_id, user):
        raise NotImplementedError

    def shared_with(self, doc_id):
        raise NotImplementedError


class TinyReader:
    """All the after-version widget needs: two methods, no inheritance."""

    def __init__(self, docs: dict[str, str]) -> None:
        self.docs = docs

    def read(self, doc_id):
        return self.docs[doc_id]

    def list_ids(self, prefix=""):
        return sorted(d for d in self.docs if d.startswith(prefix))


DOCS = {"reports/2026-01": "Jan figures", "reports/2026-02": "Feb figures", "notes/x": "n"}


def test_both_widgets_render_the_same():
    old = before.ReportWidget(StubStoreForWidget(DOCS)).render()
    new = after.ReportWidget(TinyReader(DOCS)).render()
    assert new == old == "Latest (reports/2026-02):\nFeb figures\n\nAlso: reports/2026-01"


def test_fat_interface_cannot_be_partially_implemented():
    class OnlyReads(before.DocumentStore):
        def read(self, doc_id):
            return ""

    with pytest.raises(TypeError, match="abstract"):
        OnlyReads()


def test_the_full_store_still_satisfies_every_small_protocol():
    store = after.InMemoryDocumentStore()
    store.write("reports/a", "v1")
    store.write("reports/a", "v2")
    assert after.ReportWidget(store).render().startswith("Latest (reports/a):\nv2")
    assert after.VersionRestorer(store).undo_last_edit("reports/a") == 1
    assert store.read("reports/a") == "v1"


def test_version_restorer_needs_history():
    store = after.InMemoryDocumentStore()
    store.write("doc", "only version")
    with pytest.raises(ValueError):
        after.VersionRestorer(store).undo_last_edit("doc")
