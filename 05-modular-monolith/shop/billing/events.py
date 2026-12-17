"""PUBLIC events published by the billing module."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class InvoicePaid:
    invoice_id: str
    order_id: str
