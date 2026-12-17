from decimal import Decimal as D

import pytest
from shop.app import build_shop
from shop.billing.events import InvoicePaid
from shop.catalog.api import OutOfStock, UnknownProduct
from shop.ordering.api import LineRequest
from shop.ordering.events import OrderPlaced

PRODUCTS = [("KB-1", "Keyboard", "49.99", 10), ("MS-1", "Mouse", "19.50", 2)]


@pytest.fixture
def shop():
    return build_shop(PRODUCTS)


def test_order_to_invoice_to_paid_across_three_modules(shop):
    summary = shop.ordering.place_order("cust-1", [LineRequest("KB-1", 2), LineRequest("MS-1", 1)])
    assert summary.total == D("119.48")
    assert summary.status == "awaiting_payment"

    [invoice] = shop.billing.invoices_for("cust-1")  # created by reacting to OrderPlaced
    assert (invoice.net, invoice.vat, invoice.gross) == (D("119.48"), D("23.90"), D("143.38"))

    shop.billing.pay(invoice.invoice_id)
    assert shop.ordering.order(summary.order_id).status == "paid"  # via InvoicePaid
    assert [type(e) for e in shop.bus.published] == [OrderPlaced, InvoicePaid]


def test_stock_is_reserved_through_the_catalog_api(shop):
    shop.ordering.place_order("cust-1", [LineRequest("MS-1", 2)])
    assert shop.catalog.product("MS-1").available == 0
    with pytest.raises(OutOfStock):
        shop.ordering.place_order("cust-2", [LineRequest("MS-1", 1)])


def test_a_failed_order_releases_what_it_already_reserved(shop):
    with pytest.raises(OutOfStock):
        shop.ordering.place_order("cust-1", [LineRequest("KB-1", 3), LineRequest("MS-1", 5)])
    assert shop.catalog.product("KB-1").available == 10
    assert shop.bus.published == []
    assert shop.billing.invoices_for("cust-1") == []


def test_unknown_product(shop):
    with pytest.raises(UnknownProduct):
        shop.ordering.place_order("cust-1", [LineRequest("NOPE", 1)])


def test_modules_hand_out_snapshots_not_their_internals(shop):
    info = shop.catalog.product("KB-1")
    with pytest.raises(AttributeError):
        info.available = 999  # type: ignore[misc]  # frozen DTO, not the live record
    assert shop.catalog.product("KB-1").available == 10


def test_paying_twice_is_rejected(shop):
    shop.ordering.place_order("cust-1", [LineRequest("KB-1", 1)])
    [invoice] = shop.billing.invoices_for("cust-1")
    shop.billing.pay(invoice.invoice_id)
    with pytest.raises(ValueError, match="already paid"):
        shop.billing.pay(invoice.invoice_id)
