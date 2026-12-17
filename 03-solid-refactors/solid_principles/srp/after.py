"""AFTER: one unit per reason to change, plus a thin coordinator.

* ``parse_timesheet``  → changes when the CSV format changes
* ``calculate``        → changes when pricing rules change (pure, the most tested part)
* ``render_text``      → changes when the layout changes
* ``InvoiceMailer``    → changes when delivery changes (sending is injected)
* ``InvoiceService``   → only wires the steps together; it has almost no logic of its own

The output is byte-for-byte identical to the "before" version, which is proven in the
tests. A refactor changes structure, never behaviour.

SRP doesn't mean "one function per class". It means *one reason to change*. These units
could live in one module or four; what matters is that each can change on its own.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from email.message import EmailMessage

CENTS = Decimal("0.01")


@dataclass(frozen=True)
class TimeEntry:
    date: str
    task: str
    hours: Decimal


@dataclass(frozen=True)
class InvoiceLine:
    entry: TimeEntry
    amount: Decimal


@dataclass(frozen=True)
class Invoice:
    lines: tuple[InvoiceLine, ...]
    subtotal: Decimal
    discount: Decimal
    vat: Decimal

    @property
    def total(self) -> Decimal:
        return self.subtotal - self.discount + self.vat


# --- Parsing (owner: operations) ----------------------------------------------------------


def parse_timesheet(csv_text: str) -> list[TimeEntry]:
    entries = []
    for row in csv.DictReader(io.StringIO(csv_text)):
        hours = Decimal(row["hours"])
        if hours <= 0:
            raise ValueError(f"Invalid hours on {row['date']}")
        entries.append(TimeEntry(row["date"], row["task"].strip(), hours))
    if not entries:
        raise ValueError("Timesheet is empty")
    return entries


# --- Pricing (owner: finance) -------------------------------------------------------------


@dataclass(frozen=True)
class PricingPolicy:
    vat_rate: Decimal = Decimal("0.20")
    discount_threshold: Decimal = Decimal("10000")
    discount_rate: Decimal = Decimal("0.05")


def calculate(
    entries: list[TimeEntry], hourly_rate: Decimal, policy: PricingPolicy = PricingPolicy()
) -> Invoice:
    lines = tuple(InvoiceLine(e, e.hours * hourly_rate) for e in entries)
    subtotal = sum((line.amount for line in lines), Decimal("0"))
    discount = Decimal("0")
    if subtotal > policy.discount_threshold:
        discount = (subtotal * policy.discount_rate).quantize(CENTS, ROUND_HALF_UP)
    vat = ((subtotal - discount) * policy.vat_rate).quantize(CENTS, ROUND_HALF_UP)
    return Invoice(lines, subtotal, discount, vat)


# --- Layout (owner: brand team) -----------------------------------------------------------


def render_text(invoice: Invoice, client: str) -> str:
    out = [f"INVOICE: {client}", ""]
    for line in invoice.lines:
        e = line.entry
        out.append(f"{e.date}  {e.task:<30} {e.hours:>6}h  £{line.amount:>10.2f}")
    out += ["", f"{'Subtotal':<44} £{invoice.subtotal:>10.2f}"]
    if invoice.discount:
        out.append(f"{'Volume discount (5%)':<44} -£{invoice.discount:>9.2f}")
    out += [f"{'VAT (20%)':<44} £{invoice.vat:>10.2f}", f"{'TOTAL':<44} £{invoice.total:>10.2f}"]
    return "\n".join(out)


# --- Delivery (owner: IT) -----------------------------------------------------------------


class InvoiceMailer:
    def __init__(self, send: Callable[[EmailMessage], object]) -> None:
        self._send = send  # e.g. smtplib.SMTP(host).send_message, or list.append in tests

    def deliver(self, to: str, client: str, body: str) -> None:
        message = EmailMessage()
        message["To"], message["Subject"] = to, f"Invoice for {client}"
        message.set_content(body)
        self._send(message)


# --- Coordinator --------------------------------------------------------------------------


class InvoiceService:
    def __init__(
        self,
        mailer: InvoiceMailer,
        policy: PricingPolicy = PricingPolicy(),
        render: Callable[[Invoice, str], str] = render_text,
    ) -> None:
        self._mailer = mailer
        self._policy = policy
        self._render = render

    def bill(self, timesheet_csv: str, client: str, email: str, hourly_rate: Decimal) -> Invoice:
        invoice = calculate(parse_timesheet(timesheet_csv), hourly_rate, self._policy)
        self._mailer.deliver(email, client, self._render(invoice, client))
        return invoice
