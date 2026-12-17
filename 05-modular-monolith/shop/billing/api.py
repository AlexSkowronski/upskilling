"""PUBLIC API of the billing module.

Billing listens for ``ordering.events.OrderPlaced`` and raises an invoice. It depends on
ordering's *events*, never on its internals, and ordering doesn't depend on billing at all.
That one-way arrow is what keeps the modules free of cycles.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from shop.billing._invoices import Invoice
from shop.billing.events import InvoicePaid
from shop.ordering.events import OrderPlaced
from shop.shared.api import EventBus


@dataclass(frozen=True)
class InvoiceView:
    invoice_id: str
    order_id: str
    net: Decimal
    vat: Decimal
    gross: Decimal
    paid: bool


class UnknownInvoice(Exception):
    pass


class BillingApi:
    def __init__(self, bus: EventBus, new_id: Callable[[], str]) -> None:
        self._bus = bus
        self._new_id = new_id
        self._invoices: dict[str, Invoice] = {}

    def on_order_placed(self, event: OrderPlaced) -> None:
        invoice = Invoice(self._new_id(), event.order_id, event.customer_id, event.total)
        self._invoices[invoice.invoice_id] = invoice

    def invoices_for(self, customer_id: str) -> list[InvoiceView]:
        return [self._view(i) for i in self._invoices.values() if i.customer_id == customer_id]

    def pay(self, invoice_id: str) -> None:
        invoice = self._invoices.get(invoice_id)
        if invoice is None:
            raise UnknownInvoice(invoice_id)
        if invoice.paid:
            raise ValueError(f"{invoice_id} is already paid")
        invoice.paid = True
        self._bus.publish(InvoicePaid(invoice.invoice_id, invoice.order_id))

    @staticmethod
    def _view(i: Invoice) -> InvoiceView:
        return InvoiceView(i.invoice_id, i.order_id, i.net, i.vat, i.gross, i.paid)
