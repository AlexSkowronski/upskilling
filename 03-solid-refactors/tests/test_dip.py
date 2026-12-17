from datetime import date
from decimal import Decimal as D

import pytest
from solid_principles.dip import after, before
from solid_principles.dip.before import Order

DAY = date(2026, 1, 5)
ORDERS = [
    Order("1", "North", D("100.00")),
    Order("2", "South", D("250.50")),
    Order("3", "North", D("49.50")),
    Order("4", "South", D("999.00"), refunded=True),
]
EXPECTED_CSV = "region,total\nNorth,149.50\nSouth,250.50\n"
EXPECTED_SUMMARY = "Sales for 2026-01-05: £400.00 across 2 regions"


def test_before_needs_six_patches_just_to_run(monkeypatch):
    stored, posted = {}, []

    class FakeDate(date):
        @classmethod
        def today(cls):
            return date(2026, 1, 6)

    monkeypatch.setattr(before, "date", FakeDate)  # 1. today's date
    monkeypatch.setenv("WAREHOUSE_DSN", "postgres://fake")  # 2. env var for the db
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://fake")  # 3. env var for Slack
    monkeypatch.setattr(before.WarehouseDb, "orders_on", lambda self, day: ORDERS)  # 4.
    monkeypatch.setattr(before.S3Bucket, "put", lambda self, k, b: stored.update({k: b}))  # 5.
    monkeypatch.setattr(before.SlackWebhook, "post", lambda self, text: posted.append(text))  # 6.

    before.DailySalesReportJob().run()
    assert stored == {"sales/2026-01-05.csv": EXPECTED_CSV.encode()}
    assert posted == [EXPECTED_SUMMARY]


def test_before_fails_without_infrastructure(monkeypatch):
    monkeypatch.delenv("WAREHOUSE_DSN", raising=False)
    with pytest.raises(RuntimeError, match="WAREHOUSE_DSN"):
        before.DailySalesReportJob().run()


# --- After: plain fakes, passed in ------------------------------------------------------


class FakeOrders:
    def orders_on(self, day):
        return ORDERS if day == DAY else []


class FakeStore(dict):
    def put(self, key, body):
        self[key] = body


class FakeAnnouncer(list):
    def post(self, text):
        self.append(text)


def test_after_runs_with_simple_fakes():
    store, announcer = FakeStore(), FakeAnnouncer()
    after.DailySalesReportJob(FakeOrders(), store, announcer).run(DAY)
    assert store == {"sales/2026-01-05.csv": EXPECTED_CSV.encode()}
    assert announcer == [EXPECTED_SUMMARY]


def test_the_report_itself_is_a_pure_function():
    report = after.build_report(DAY, ORDERS)
    assert report.totals == {"North": D("149.50"), "South": D("250.50")}
    assert report.to_csv() == EXPECTED_CSV


def test_empty_day():
    report = after.build_report(DAY, [])
    assert report.summary() == "Sales for 2026-01-05: £0.00 across 0 regions"
