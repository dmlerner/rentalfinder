"""Tests for commute scoring."""

import pytest

from src.scoring.commute_scorer import calc_commute_score, calc_drive_time_score


class TestCalcDriveTimeScore:
    """Tests for single drive time scoring (0-100 scale, linear)."""

    def test_zero_commute(self):
        """0 mins = 100."""
        assert calc_drive_time_score(0) == 100

    def test_short_commute(self):
        """Short commutes score high."""
        assert calc_drive_time_score(15) == 75  # 15/60 = 0.25, 1-0.25 = 0.75 -> 75

    def test_medium_commute(self):
        """Medium commutes score medium."""
        assert calc_drive_time_score(30) == 50  # 30/60 = 0.5, 1-0.5 = 0.5 -> 50

    def test_long_commute(self):
        """Long commutes score low."""
        assert calc_drive_time_score(45) == 25  # 45/60 = 0.75, 1-0.75 = 0.25 -> 25

    def test_max_commute(self):
        """60+ mins = 0."""
        assert calc_drive_time_score(60) == 0
        assert calc_drive_time_score(90) == 0

    def test_none_returns_none(self):
        """None drive time = None."""
        assert calc_drive_time_score(None) is None


class TestCalcCommuteScore:
    """Tests for weighted commute score."""

    def test_all_zero(self):
        """All zero commutes = 100."""
        score = calc_commute_score(work=0, oakdale=0, alex=0)
        assert score == 100

    def test_work_weighted_highest(self):
        """Work commute matters most."""
        # Bad work, good others
        bad_work = calc_commute_score(work=60, oakdale=0, alex=0)
        # Good work, bad others
        good_work = calc_commute_score(work=0, oakdale=60, alex=60)
        assert good_work > bad_work

    def test_alex_weighted_lowest(self):
        """Alex commute matters least."""
        # Only alex is bad
        bad_alex = calc_commute_score(work=0, oakdale=0, alex=60)
        # Only oakdale is bad
        bad_oakdale = calc_commute_score(work=0, oakdale=60, alex=0)
        assert bad_alex > bad_oakdale  # Bad alex hurts less

    def test_all_none_returns_none(self):
        """All None drive times returns None."""
        score = calc_commute_score(work=None, oakdale=None, alex=None)
        assert score is None

    def test_partial_none_uses_median(self):
        """Partial None drive times use 50 for missing."""
        # Only work provided (0 mins = 100)
        score = calc_commute_score(work=0, oakdale=None, alex=None)
        # work=100*0.6 + oakdale=50*0.3 + alex=50*0.1 = 60 + 15 + 5 = 80
        assert score == 80
