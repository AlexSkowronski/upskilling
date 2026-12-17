"""Quote pricing: a legacy function and its refactored replacement.

``legacy_quote`` is the kind of code you inherit: nested ifs, magic numbers, no tests, and
nobody sure what all the rules are. Before refactoring it, a **characterisation test** (also
called a golden master) records what it does *today* for hundreds of inputs, bugs and all.
``quote`` must then match that recording exactly. See ``tests/test_characterisation.py``.

The odd rule worth noticing: in the legacy code, ``FIRSTYEAR`` gives 50% off only on annual
plans, and is silently ignored for monthly ones. Is that a bug or a business rule? The
characterisation test doesn't decide; it preserves it, and the question goes to the product owner.

``prorate`` and ``split_evenly`` are small pure functions, perfect for property-based tests.
"""

from __future__ import annotations

from dataclasses import dataclass


def legacy_quote(plan: str, seats: int, annual: bool, coupon: str | None) -> int:
    if seats < 1:
        raise ValueError("need at least one seat")
    if plan == "starter":
        p = 800
        if seats > 5:
            raise ValueError("starter is max 5 seats")
    elif plan == "team":
        p = 1500
        if seats >= 10:
            p = 1350
            if seats >= 50:
                p = 1200
    elif plan == "enterprise":
        if seats < 20:
            raise ValueError("enterprise needs 20+ seats")
        p = 2500
    else:
        raise ValueError("unknown plan " + plan)
    total = p * seats
    if annual:
        total = total * 12
        total = total - total // 6  # two months free
    if coupon:
        if coupon == "SAVE10":
            total = total - total // 10
        elif coupon == "FIRSTYEAR":
            if annual:
                total = total // 2
        else:
            raise ValueError("bad coupon " + coupon)
    return total


# --- The refactored version --------------------------------------------------------------


@dataclass(frozen=True)
class Plan:
    name: str
    min_seats: int
    max_seats: int | None
    tiers: tuple[tuple[int, int], ...]  # (from_seats, pence per seat per month), ascending

    def seat_price(self, seats: int) -> int:
        return [price for from_seats, price in self.tiers if seats >= from_seats][-1]


PLANS = {
    p.name: p
    for p in (
        Plan("starter", 1, 5, ((1, 800),)),
        Plan("team", 1, None, ((1, 1500), (10, 1350), (50, 1200))),
        Plan("enterprise", 20, None, ((20, 2500),)),
    )
}


def quote(plan_name: str, seats: int, annual: bool, coupon: str | None) -> int:
    if seats < 1:
        raise ValueError("need at least one seat")
    plan = PLANS.get(plan_name)
    if plan is None:
        raise ValueError("unknown plan " + plan_name)
    if seats < plan.min_seats:
        raise ValueError(f"{plan.name} needs {plan.min_seats}+ seats")
    if plan.max_seats is not None and seats > plan.max_seats:
        raise ValueError(f"{plan.name} is max {plan.max_seats} seats")

    monthly = plan.seat_price(seats) * seats
    total = monthly * 12 - (monthly * 12) // 6 if annual else monthly  # 2 months free
    return _apply_coupon(total, coupon, annual)


def _apply_coupon(total: int, coupon: str | None, annual: bool) -> int:
    if coupon is None:
        return total
    if coupon == "SAVE10":
        return total - total // 10
    if coupon == "FIRSTYEAR":
        return total // 2 if annual else total  # preserved from legacy: see module docstring
    raise ValueError("bad coupon " + coupon)


# --- Small pure functions for property-based testing -------------------------------------


def split_evenly(total_pence: int, parts: int) -> list[int]:
    """Split a bill into ``parts`` shares that differ by at most 1p and sum to the total."""
    if parts < 1:
        raise ValueError("parts must be at least 1")
    base, remainder = divmod(total_pence, parts)
    return [base + 1 if i < remainder else base for i in range(parts)]


def prorate(price_pence: int, days_used: int, days_in_period: int) -> int:
    """The share of a period's price for the days used, rounded down to whole pence."""
    if not 0 <= days_used <= days_in_period or days_in_period <= 0:
        raise ValueError("days_used must be between 0 and days_in_period")
    return price_pence * days_used // days_in_period
