"""Architecture tests: the module rules are checked on every test run, like any other test."""

from pathlib import Path

from boundaries.checker import SHOP_RULES, Rules, check

SHOP_DIR = Path(__file__).parent.parent / "shop"


def test_the_shop_respects_its_module_boundaries():
    violations = check(SHOP_DIR)
    assert violations == [], "\n".join(map(str, violations))


def test_the_declared_dependency_graph_has_no_cycles():
    assert SHOP_RULES.cycles() == []


def make_package(root: Path, files: dict[str, str]) -> Path:
    shop = root / "shop"
    for name, source in files.items():
        path = shop / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source)
    return shop


def test_catches_imports_of_private_modules(tmp_path):
    shop = make_package(tmp_path, {
        "billing/api.py": "from shop.ordering._orders import Order\n",
    })
    [violation] = check(shop)
    assert violation.line == 1
    assert "reaches into 'ordering' internals" in violation.reason


def test_catches_dependencies_that_are_not_allowed(tmp_path):
    shop = make_package(tmp_path, {
        "ordering/api.py": "import os\nfrom shop.billing.api import BillingApi\n",
        "catalog/api.py": "from shop.ordering import events\n",
    })
    reasons = sorted(v.reason for v in check(shop))
    assert reasons == [
        "'catalog' may not depend on 'ordering'",
        "'ordering' may not depend on 'billing'",
    ]


def test_resolves_relative_imports(tmp_path):
    shop = make_package(tmp_path, {
        "billing/api.py": "from ..ordering import _orders\nfrom .events import X\n",
    })
    [violation] = check(shop)
    assert violation.imported == "shop.ordering._orders"


def test_allows_public_imports_and_the_composition_root(tmp_path):
    shop = make_package(tmp_path, {
        "billing/api.py": "from shop.ordering.events import OrderPlaced\n",
        "app.py": "from shop.billing._invoices import Invoice\n",  # the root may wire anything
    })
    assert check(shop) == []


def test_cycle_detection():
    rules = Rules("shop", {"a": frozenset({"b"}), "b": frozenset({"c"}), "c": frozenset({"a"})})
    assert rules.cycles() == [["a", "b", "c", "a"]]
