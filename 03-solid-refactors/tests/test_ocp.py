from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal as D

import pytest
from solid_principles.ocp import after, before
from solid_principles.ocp.before import CartItem

CART = [
    CartItem("TSHIRT", "clothing", D("15.00"), 5),
    CartItem("MUG", "kitchen", D("8.50"), 2),
    CartItem("HOODIE", "clothing", D("40.00"), 1),
]

CONFIGS = [
    [{"type": "percent_off", "percent": 10}],
    [{"type": "fixed_off", "amount": "5", "min_spend": 100}],
    [{"type": "fixed_off", "amount": "5", "min_spend": 500}],
    [{"type": "buy_x_get_y", "sku": "TSHIRT", "buy": 2, "free": 1}],
    [{"type": "category_percent", "category": "clothing", "percent": 20}],
    [{"type": "percent_off", "percent": 60}, {"type": "percent_off", "percent": 60}],  # capped
]


@pytest.mark.parametrize("configs", CONFIGS)
def test_refactor_gives_identical_discounts(configs):
    promotions = [after.from_config(c) for c in configs]
    assert after.total_discount(CART, promotions) == before.total_discount(CART, configs)


def test_discount_never_exceeds_the_subtotal():
    promotions = [after.FixedOff(amount="1000")]
    assert after.total_discount(CART, promotions) == D("132.00")


def test_a_new_promotion_needs_no_edits_to_existing_code():
    @after.promotion("cheapest_item_free")
    @dataclass(frozen=True)
    class CheapestItemFree:
        def discount(self, cart: Sequence[CartItem]) -> D:
            return min(i.unit_price for i in cart)

    promotions = [after.from_config({"type": "cheapest_item_free"})]
    assert after.total_discount(CART, promotions) == D("8.50")


def test_unknown_promotion_types_are_rejected_by_both():
    with pytest.raises(ValueError):
        before.total_discount(CART, [{"type": "mystery"}])
    with pytest.raises(ValueError):
        after.from_config({"type": "mystery"})
