"""Direct tests for `_years_weighted` in house.py.

The years-weighted blend is the floor / envelope / ceiling / trend
aggregator across the three school levels. A bug in it would silently
shift every house composite without triggering an obvious test failure
in the data-file-dependent integration tests.

These tests use LEVEL_WEIGHTS directly so they survive a
weight-rebalancing edit (the assertions key on the constant, not on
hardcoded 0.30/0.20/0.50 magic numbers).
"""

from __future__ import annotations

import pytest

from src.scoring.schools.house import LEVEL_WEIGHTS, _years_weighted


def test_all_three_present_matches_weighted_sum():
    """All levels present → straight weighted average of LEVEL_WEIGHTS."""
    per = {"elementary": 80.0, "middle": 60.0, "high": 90.0}
    expected = (
        LEVEL_WEIGHTS["elementary"] * 80.0
        + LEVEL_WEIGHTS["middle"] * 60.0
        + LEVEL_WEIGHTS["high"] * 90.0
    )
    # LEVEL_WEIGHTS sums to 1.0 so the weighted sum is the final blend.
    assert _years_weighted(per) == pytest.approx(expected)


def test_one_level_missing_redistributes_to_others():
    """Missing level → remaining levels' weights re-normalize to 1."""
    per = {"elementary": 80.0, "middle": 60.0}  # no HS
    # Re-normalized weights: each contribution / (wE + wM)
    wE = LEVEL_WEIGHTS["elementary"]
    wM = LEVEL_WEIGHTS["middle"]
    expected = (wE * 80.0 + wM * 60.0) / (wE + wM)
    assert _years_weighted(per) == pytest.approx(expected)


def test_single_level_returns_that_value():
    """Only one level present → return its raw value (weights collapse)."""
    assert _years_weighted({"high": 75.0}) == pytest.approx(75.0)
    assert _years_weighted({"elementary": 85.0}) == pytest.approx(85.0)
    assert _years_weighted({"middle": 50.0}) == pytest.approx(50.0)


def test_explicit_none_values_ignored():
    """None values for any level are treated as missing — not 0.0."""
    per = {"elementary": 80.0, "middle": None, "high": 60.0}
    wE = LEVEL_WEIGHTS["elementary"]
    wH = LEVEL_WEIGHTS["high"]
    expected = (wE * 80.0 + wH * 60.0) / (wE + wH)
    assert _years_weighted(per) == pytest.approx(expected)
    # Regression guard: if middle=None were treated as 0.0, the result
    # would be DRAGGED DOWN by the middle weight. Check that doesn't happen.
    assert _years_weighted(per) > 60.0


def test_all_none_returns_none():
    per = {"elementary": None, "middle": None, "high": None}
    assert _years_weighted(per) is None


def test_empty_dict_returns_none():
    """Empty input → None, not div-by-zero."""
    assert _years_weighted({}) is None


def test_zero_values_pass_through():
    """0.0 is a valid signal (not the same as None)."""
    per = {"elementary": 0.0, "middle": 0.0, "high": 0.0}
    assert _years_weighted(per) == pytest.approx(0.0)


def test_unknown_keys_silently_ignored():
    """Keys outside LEVEL_WEIGHTS don't influence the blend.

    Defensive — if a caller accidentally passes a typo'd level
    ('elementary_' or 'highschool'), the function shouldn't crash
    or include the value.
    """
    per = {"elementary": 80.0, "middle": 60.0, "high": 90.0, "junior": 50.0}
    expected = (
        LEVEL_WEIGHTS["elementary"] * 80.0
        + LEVEL_WEIGHTS["middle"] * 60.0
        + LEVEL_WEIGHTS["high"] * 90.0
    )
    assert _years_weighted(per) == pytest.approx(expected)


def test_level_weights_invariant_sums_to_one():
    """LEVEL_WEIGHTS itself must sum to 1.0 for the blend math to hold.

    If a future edit rebalances the weights without preserving this
    invariant, the redistribution math still works (it re-normalizes
    against the present weights) but the all-three-present case would
    produce a scaled-down composite. This guard catches that.
    """
    assert sum(LEVEL_WEIGHTS.values()) == pytest.approx(1.0)
