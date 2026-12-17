from decimal import Decimal as D

import pytest
from solid_principles.srp import after, before

TIMESHEET = """date,task,hours
2026-01-05,Discovery workshop,6
2026-01-06,API design  ,7.5
2026-01-07,Implementation,8
"""
BIG_TIMESHEET = "date,task,hours\n" + "".join(f"2026-02-{d:02d},Build,8\n" for d in range(1, 21))


@pytest.mark.parametrize("timesheet", [TIMESHEET, BIG_TIMESHEET])
def test_refactor_keeps_the_exact_same_output(timesheet):
    """A characterisation test: 'after' must behave exactly like 'before'."""
    old = before.InvoiceProcessor().process(timesheet, "Acme Ltd", "a@acme.test", D("95"),
                                            send=False)
    invoice = after.calculate(after.parse_timesheet(timesheet), D("95"))
    assert after.render_text(invoice, "Acme Ltd") == old


def test_pricing_is_testable_without_csv_or_email():
    entries = [after.TimeEntry("d", "t", D("10"))]
    invoice = after.calculate(entries, D("100"))
    assert (invoice.subtotal, invoice.discount, invoice.vat, invoice.total) == (
        D("1000"), D("0"), D("200.00"), D("1200.00"),
    )


def test_volume_discount_applies_above_the_threshold():
    entries = [after.TimeEntry("d", "t", D("160"))]
    invoice = after.calculate(entries, D("95"))  # 15,200 subtotal
    assert invoice.discount == D("760.00")
    assert invoice.vat == D("2888.00")


def test_finance_can_change_policy_without_touching_anything_else():
    entries = [after.TimeEntry("d", "t", D("10"))]
    no_vat = after.PricingPolicy(vat_rate=D("0"))
    assert after.calculate(entries, D("100"), no_vat).total == D("1000")


@pytest.mark.parametrize("bad", ["date,task,hours\n", "date,task,hours\n2026-01-01,x,0\n"])
def test_parsing_rejects_bad_timesheets(bad):
    with pytest.raises(ValueError):
        after.parse_timesheet(bad)


def test_service_sends_the_rendered_invoice():
    sent = []
    service = after.InvoiceService(after.InvoiceMailer(sent.append))
    invoice = service.bill(TIMESHEET, "Acme Ltd", "a@acme.test", D("95"))
    [message] = sent
    assert message["To"] == "a@acme.test"
    assert f"£{invoice.total:>10.2f}" in message.get_content()
