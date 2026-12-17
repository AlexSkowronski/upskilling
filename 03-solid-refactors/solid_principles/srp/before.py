"""BEFORE: one class, four reasons to change.

``InvoiceProcessor.process`` parses a timesheet CSV, works out the money, lays out the
invoice and emails it. Four different people would ask for changes to this one method:

* Operations changes the timesheet export format       → parsing changes
* Finance changes the VAT rate or discount policy      → calculation changes
* The brand team wants a new invoice layout            → rendering changes
* IT moves email to a provider's API                   → delivery changes

Each change risks breaking the other three, and the money logic, the part that most
needs tests, can't be tested without CSV text and an SMTP switch.
"""

from __future__ import annotations

import csv
import io
import smtplib
from decimal import ROUND_HALF_UP, Decimal
from email.message import EmailMessage


class InvoiceProcessor:
    VAT_RATE = Decimal("0.20")
    VOLUME_DISCOUNT_THRESHOLD = Decimal("10000")
    VOLUME_DISCOUNT_RATE = Decimal("0.05")

    def __init__(self, smtp_host: str = "localhost") -> None:
        self.smtp_host = smtp_host

    def process(
        self,
        timesheet_csv: str,
        client: str,
        client_email: str,
        hourly_rate: Decimal,
        send: bool = True,
    ) -> str:
        # 1. Parse
        entries = []
        for row in csv.DictReader(io.StringIO(timesheet_csv)):
            hours = Decimal(row["hours"])
            if hours <= 0:
                raise ValueError(f"Invalid hours on {row['date']}")
            entries.append((row["date"], row["task"].strip(), hours))
        if not entries:
            raise ValueError("Timesheet is empty")

        # 2. Calculate
        cents = Decimal("0.01")
        subtotal = sum((hours * hourly_rate for _, _, hours in entries), Decimal("0"))
        discount = Decimal("0")
        if subtotal > self.VOLUME_DISCOUNT_THRESHOLD:
            discount = (subtotal * self.VOLUME_DISCOUNT_RATE).quantize(cents, ROUND_HALF_UP)
        vat = ((subtotal - discount) * self.VAT_RATE).quantize(cents, ROUND_HALF_UP)
        total = subtotal - discount + vat

        # 3. Render
        lines = [f"INVOICE: {client}", ""]
        for date, task, hours in entries:
            lines.append(f"{date}  {task:<30} {hours:>6}h  £{hours * hourly_rate:>10.2f}")
        lines += ["", f"{'Subtotal':<44} £{subtotal:>10.2f}"]
        if discount:
            lines.append(f"{'Volume discount (5%)':<44} -£{discount:>9.2f}")
        lines += [f"{'VAT (20%)':<44} £{vat:>10.2f}", f"{'TOTAL':<44} £{total:>10.2f}"]
        text = "\n".join(lines)

        # 4. Deliver
        if send:
            message = EmailMessage()
            message["To"], message["Subject"] = client_email, f"Invoice for {client}"
            message.set_content(text)
            with smtplib.SMTP(self.smtp_host) as smtp:
                smtp.send_message(message)

        return text
