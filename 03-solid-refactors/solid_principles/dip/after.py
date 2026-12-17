"""AFTER: the policy owns small interfaces; the details plug into them.

* The job depends on three abstractions it defines: ``OrderSource``, ``ReportStore`` and
  ``Announcer``. The Postgres, S3 and Slack clients implement them. The dependency now points
  from the details *to* the policy: that's the "inversion".
* The report itself is a pure function, ``build_report``, which is trivial to test.
* The date is a parameter. "Yesterday" is decided by whoever runs the job.
* ``make_production_job`` is the composition root: the only code that knows about
  environment variables and concrete clients.

Notice the interfaces are named for what the *job* needs (a source of orders), not for the
technology (``PostgresClient``). That's what lets you swap a CSV file or an API in later.
"""

from __future__ import annotations

import csv
import io
import os
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from solid_principles.dip.before import Order, S3Bucket, SlackWebhook, WarehouseDb


class OrderSource(Protocol):
    def orders_on(self, day: date) -> list[Order]: ...


class ReportStore(Protocol):
    def put(self, key: str, body: bytes) -> None: ...


class Announcer(Protocol):
    def post(self, text: str) -> None: ...


@dataclass(frozen=True)
class SalesReport:
    day: date
    totals: dict[str, Decimal]

    @property
    def grand_total(self) -> Decimal:
        return sum(self.totals.values(), Decimal("0"))

    def to_csv(self) -> str:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(["region", "total"])
        for region in sorted(self.totals):
            writer.writerow([region, f"{self.totals[region]:.2f}"])
        return buffer.getvalue()

    def summary(self) -> str:
        return (
            f"Sales for {self.day}: £{self.grand_total:,.2f} across {len(self.totals)} regions"
        )


def build_report(day: date, orders: Iterable[Order]) -> SalesReport:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for order in orders:
        if not order.refunded:
            totals[order.region] += order.amount
    return SalesReport(day, dict(totals))


class DailySalesReportJob:
    def __init__(self, orders: OrderSource, store: ReportStore, announcer: Announcer) -> None:
        self._orders = orders
        self._store = store
        self._announcer = announcer

    def run(self, day: date) -> SalesReport:
        report = build_report(day, self._orders.orders_on(day))
        self._store.put(f"sales/{day}.csv", report.to_csv().encode())
        self._announcer.post(report.summary())
        return report


def make_production_job() -> DailySalesReportJob:
    """Composition root: the only place that knows about real clients and env vars."""
    return DailySalesReportJob(
        orders=WarehouseDb(),
        store=S3Bucket("company-reports"),
        announcer=SlackWebhook(os.environ["SLACK_WEBHOOK_URL"]),
    )
