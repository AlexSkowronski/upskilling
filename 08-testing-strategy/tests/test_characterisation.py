"""Characterisation (golden master) tests: pin down what legacy code does *today*.

1. Run ``legacy_quote`` over a grid of inputs and save every result (or error) to
   ``golden/quotes.json``. That file is committed and reviewed like code.
2. Check that the legacy code still matches it, so the snapshot is trustworthy.
3. Check that the refactored ``quote`` matches it for **every** input.

To update the snapshot after an *intended* behaviour change, run:
``REGENERATE_GOLDEN=1 uv run pytest 08-testing-strategy`` and review the diff.
"""

import itertools
import json
import os
from pathlib import Path

import pytest
from subscriptions.pricing import legacy_quote, quote

GOLDEN = Path(__file__).parent / "golden" / "quotes.json"
GRID = list(itertools.product(
    ["starter", "team", "enterprise", "unknown"],
    [0, 1, 5, 6, 9, 10, 19, 20, 49, 50, 120],
    [False, True],
    [None, "SAVE10", "FIRSTYEAR", "BOGUS"],
))


def key(plan, seats, annual, coupon) -> str:
    return f"{plan}|{seats}|{'annual' if annual else 'monthly'}|{coupon}"


def outcome(fn, *args) -> int | str:
    """A result, or the kind of error. Errors are part of the behaviour too."""
    try:
        return fn(*args)
    except ValueError:
        return "error"


def snapshot(fn) -> dict[str, int | str]:
    return {key(*args): outcome(fn, *args) for args in GRID}


if os.environ.get("REGENERATE_GOLDEN"):
    GOLDEN.write_text(json.dumps(snapshot(legacy_quote), indent=1, sort_keys=True) + "\n")


@pytest.fixture(scope="module")
def golden() -> dict[str, int | str]:
    return json.loads(GOLDEN.read_text())


def test_the_snapshot_covers_the_whole_grid(golden):
    assert len(golden) == len(GRID) == 352


def test_legacy_code_still_matches_its_snapshot(golden):
    assert snapshot(legacy_quote) == golden


def test_refactored_code_matches_the_snapshot_for_every_input(golden):
    mismatches = {k: (v, golden[k]) for k, v in snapshot(quote).items() if v != golden[k]}
    assert mismatches == {}


def test_the_odd_rule_is_preserved_and_visible(golden):
    # FIRSTYEAR does nothing on monthly plans. Kept on purpose until the product owner decides.
    assert golden[key("team", 5, False, "FIRSTYEAR")] == golden[key("team", 5, False, None)]
    assert golden[key("team", 5, True, "FIRSTYEAR")] == golden[key("team", 5, True, None)] // 2
