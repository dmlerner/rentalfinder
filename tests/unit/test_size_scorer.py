"""Tests for size scoring."""

import pytest

from src.config.scoring import DEFAULT_CONFIG
from src.scoring.size_scorer import calc_size_score


class TestCalcSizeScore:
    """Tests for piecewise linear size scoring (0-100 scale)."""

    def test_under_min_gets_0(self):
        """Under min_sqft is minimum score."""
        assert calc_size_score(350) == 0
        assert calc_size_score(300) == 0

    def test_min_to_ideal_linear_ramp(self):
        """min_sqft to ideal_min ramps from 25 to 100."""
        cfg = DEFAULT_CONFIG.size
        assert calc_size_score(cfg.min_sqft) == 25
        assert calc_size_score(cfg.ideal_min) == 100
        # Midpoint should be ~62 (25 + 0.5 * 75 = 62.5)
        mid = (cfg.min_sqft + cfg.ideal_min) // 2
        assert calc_size_score(mid) == pytest.approx(62, abs=5)

    def test_ideal_range_gets_100(self):
        """ideal_min to ideal_max gets 100."""
        assert calc_size_score(500) == 100
        assert calc_size_score(550) == 100
        assert calc_size_score(650) == 100

    def test_diminishing_range(self):
        """ideal_max to diminish_max drops from 100 to 50."""
        cfg = DEFAULT_CONFIG.size
        assert calc_size_score(cfg.ideal_max) == 100
        assert calc_size_score(cfg.diminish_max) == 50

    def test_over_diminish_max_flat(self):
        """Over diminish_max stays at 50."""
        assert calc_size_score(900) == 50
        assert calc_size_score(1500) == 50

    def test_none_returns_none(self):
        """None sqft returns None (blank in sheet)."""
        assert calc_size_score(None) is None
