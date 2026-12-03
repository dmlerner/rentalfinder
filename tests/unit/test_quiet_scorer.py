"""Tests for quiet scoring."""

from src.scoring.quiet_scorer import calc_quiet_score


class TestCalcQuietScore:
    """Tests for noise_score to quiet_score conversion (0-100 passthrough)."""

    def test_100_is_max_quiet(self):
        assert calc_quiet_score(100) == 100

    def test_0_is_min_quiet(self):
        assert calc_quiet_score(0) == 0

    def test_50_is_middle(self):
        assert calc_quiet_score(50) == 50

    def test_linear_scaling(self):
        assert calc_quiet_score(25) == 25
        assert calc_quiet_score(75) == 75

    def test_none_returns_none(self):
        assert calc_quiet_score(None) is None
