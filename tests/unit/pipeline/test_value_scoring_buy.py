"""Tests for price scoring (symmetric target formula).

calc_price_score: peak at target, linear decline to 0 at max and symmetric floor.
calc_value_score is a deprecated alias for calc_price_score.
"""

from src.pipeline.output.scoring import calc_price_score, calc_value_score


# --- Symmetric formula tests (Example budget: target=2000, max=2500) ---

def test_price_score_at_target():
    """Price exactly at target should score 100."""
    assert calc_price_score(2000, 2000, 2500) == 100


def test_price_score_at_max():
    """Price at max should score 0."""
    assert calc_price_score(2500, 2000, 2500) == 0


def test_price_score_above_max():
    """Price above max should score 0."""
    assert calc_price_score(2600, 2000, 2500) == 0


def test_price_score_at_floor():
    """Price at symmetric floor (target - distance) should score 0."""
    # floor = 2000 - (2500 - 2000) = 1500
    assert calc_price_score(1500, 2000, 2500) == 0


def test_price_score_below_floor():
    """Price below floor should score 0."""
    assert calc_price_score(1400, 2000, 2500) == 0


def test_price_score_midpoint_above():
    """Midpoint between target and max should score 50."""
    # 2250 is halfway between 2000 and 2500
    assert calc_price_score(2250, 2000, 2500) == 50


def test_price_score_midpoint_below():
    """Midpoint between floor and target should score 50."""
    # 1750 is halfway between 1500 and 2000
    assert calc_price_score(1750, 2000, 2500) == 50


def test_price_score_quarter_above():
    """25% from target toward max should score 75."""
    # 2125 = 2000 + 0.25 * 500
    assert calc_price_score(2125, 2000, 2500) == 75


def test_price_score_quarter_below():
    """25% from target toward floor should score 75."""
    # 1875 = 2000 - 0.25 * 500
    assert calc_price_score(1875, 2000, 2500) == 75


def test_price_score_symmetry():
    """Equal distance above and below target should give same score."""
    above = calc_price_score(2200, 2000, 2500)
    below = calc_price_score(1800, 2000, 2500)
    assert above == below


# --- Buy mode tests (larger numbers, same formula) ---

def test_price_score_buy_at_target():
    """Buy mode: $700k at $700k target should score 100."""
    assert calc_price_score(700000, 700000, 800000) == 100


def test_price_score_buy_over_max():
    """Buy mode: $900k against $800k max should score 0."""
    assert calc_price_score(900000, 700000, 800000) == 0


def test_price_score_buy_at_max():
    """Buy mode: $800k at max should score 0."""
    assert calc_price_score(800000, 700000, 800000) == 0


def test_price_score_buy_at_floor():
    """Buy mode: floor = 700k - 100k = 600k, should score 0."""
    assert calc_price_score(600000, 700000, 800000) == 0


def test_price_score_buy_midpoint():
    """Buy mode: $750k midpoint between target and max should score 50."""
    assert calc_price_score(750000, 700000, 800000) == 50


# --- Edge cases ---

def test_price_score_none_price():
    """None price returns 50 (unknown)."""
    assert calc_price_score(None, 2000, 2500) == 50


def test_price_score_zero_price():
    """Zero price returns 50 (falsy)."""
    assert calc_price_score(0, 2000, 2500) == 50


def test_price_score_none_target():
    """None target returns 50."""
    assert calc_price_score(2000, 0, 2500) == 50


# --- Deprecated alias ---

def test_deprecated_alias_works():
    """calc_value_score is an alias for calc_price_score."""
    assert calc_value_score(2000, 2000, 2500) == calc_price_score(2000, 2000, 2500)
    assert calc_value_score(2250, 2000, 2500) == calc_price_score(2250, 2000, 2500)
    assert calc_value_score(1750, 2000, 2500) == calc_price_score(1750, 2000, 2500)
