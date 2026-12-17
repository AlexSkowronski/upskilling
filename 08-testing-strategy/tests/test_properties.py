"""Property-based tests with Hypothesis: state rules that must hold for ALL inputs.

An example-based test checks a few inputs you thought of. A property test describes the
*shape* of valid inputs, and Hypothesis generates hundreds, including awkward edge cases you
didn't think of (0, 1, huge numbers, the 31st of the month). When one fails, Hypothesis
*shrinks* it to the smallest failing example and reports that.
"""

from datetime import date

from hypothesis import given
from hypothesis import strategies as st
from subscriptions.pricing import legacy_quote, prorate, quote, split_evenly
from subscriptions.renewals import add_month

pence = st.integers(min_value=0, max_value=10_000_000)


@given(total=pence, parts=st.integers(min_value=1, max_value=500))
def test_split_evenly_never_loses_or_invents_a_penny(total, parts):
    shares = split_evenly(total, parts)
    assert sum(shares) == total
    assert len(shares) == parts
    assert max(shares) - min(shares) <= 1


@st.composite
def periods(draw):
    days_in_period = draw(st.integers(min_value=1, max_value=366))
    used = draw(st.integers(min_value=0, max_value=days_in_period))
    return days_in_period, used


@given(price=pence, period=periods())
def test_prorate_stays_between_nothing_and_the_full_price(price, period):
    days_in_period, used = period
    amount = prorate(price, used, days_in_period)
    assert 0 <= amount <= price
    assert prorate(price, 0, days_in_period) == 0
    assert prorate(price, days_in_period, days_in_period) == price


@given(price=pence, period=periods())
def test_prorate_never_decreases_as_more_days_are_used(price, period):
    days_in_period, used = period
    if used < days_in_period:
        assert prorate(price, used, days_in_period) <= prorate(price, used + 1, days_in_period)


@given(day=st.dates(min_value=date(2000, 1, 1), max_value=date(2100, 12, 31)))
def test_add_month_moves_exactly_one_calendar_month(day):
    nxt = add_month(day)
    assert (nxt.year * 12 + nxt.month) - (day.year * 12 + day.month) == 1
    assert nxt.day <= day.day
    if day.day <= 28:
        assert nxt.day == day.day


@given(
    plan=st.sampled_from(["starter", "team", "enterprise", "other"]),
    seats=st.integers(min_value=-5, max_value=5_000),
    annual=st.booleans(),
    coupon=st.sampled_from([None, "SAVE10", "FIRSTYEAR", "NOPE"]),
)
def test_refactored_quote_matches_legacy_for_any_input(plan, seats, annual, coupon):
    """The same idea as the golden master, but over random inputs instead of a fixed grid."""

    def run(fn):
        try:
            return fn(plan, seats, annual, coupon)
        except ValueError:
            return "error"

    assert run(quote) == run(legacy_quote)
