"""BEFORE: high-level policy depends directly on low-level details.

``DailySalesReportJob`` is business policy: "every morning, total yesterday's sales by region,
store a CSV and tell the team". But it *creates* a warehouse database client, an S3 bucket
client and a Slack webhook itself, reads environment variables, and reads today's date.

So the most important logic, the report, can't run anywhere without Postgres, S3 and Slack
credentials, and the tests have to patch six things to get it to run at all.
"""

from __future__ import annotations

import csv
import io
import os
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal


@dataclass(frozen=True)
class Order:
    order_id: str
    region: str
    amount: Decimal
    refunded: bool = False


class WarehouseDb:
    def __init__(self) -> None:
        self.dsn = os.environ.get("WAREHOUSE_DSN")
        if not self.dsn:
            raise RuntimeError("WAREHOUSE_DSN is not set")

    def orders_on(self, day: date) -> list[Order]:
        raise NotImplementedError("would run a SQL query against the warehouse")


class S3Bucket:
    def __init__(self, name: str) -> None:
        self.name = name

    def put(self, key: str, body: bytes) -> None:
        raise NotImplementedError("would upload to S3")


class SlackWebhook:
    def __init__(self, url: str) -> None:
        self.url = url

    def post(self, text: str) -> None:
        raise NotImplementedError("would POST to Slack")


class DailySalesReportJob:
    def run(self) -> None:
        day = date.today() - timedelta(days=1)
        orders = WarehouseDb().orders_on(day)

        totals: dict[str, Decimal] = defaultdict(Decimal)
        for order in orders:
            if not order.refunded:
                totals[order.region] += order.amount

        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(["region", "total"])
        for region in sorted(totals):
            writer.writerow([region, f"{totals[region]:.2f}"])

        S3Bucket("company-reports").put(f"sales/{day}.csv", buffer.getvalue().encode())
        grand_total = sum(totals.values(), Decimal("0"))
        SlackWebhook(os.environ["SLACK_WEBHOOK_URL"]).post(
            f"Sales for {day}: £{grand_total:,.2f} across {len(totals)} regions"
        )
