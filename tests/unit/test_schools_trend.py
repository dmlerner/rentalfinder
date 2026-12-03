"""Tests for the multi-year CAASPP trend module."""

from __future__ import annotations

import pytest

from src.scoring.schools.caaspp_trend import compute_trend_score


def test_trend_flat_is_fifty():
    """No change across years → score 50."""
    per_year = {
        "2022": {"avg_pct": 80.0},
        "2023": {"avg_pct": 80.0},
        "2024": {"avg_pct": 80.0},
    }
    assert compute_trend_score(per_year) == pytest.approx(50.0)


def test_trend_upward_above_fifty():
    """+1 pp/yr → 55. +5 pp/yr → 75."""
    per_year = {
        "2022": {"avg_pct": 70.0},
        "2023": {"avg_pct": 75.0},
        "2024": {"avg_pct": 80.0},
    }
    # slope = +5/yr → score = 50 + 5*5 = 75
    assert compute_trend_score(per_year) == pytest.approx(75.0)


def test_trend_downward_below_fifty():
    """-1 pp/yr → 45."""
    per_year = {
        "2022": {"avg_pct": 80.0},
        "2023": {"avg_pct": 79.0},
        "2024": {"avg_pct": 78.0},
    }
    assert compute_trend_score(per_year) == pytest.approx(45.0)


def test_trend_single_year_returns_none():
    """One data point isn't enough to compute a trend."""
    per_year = {"2024": {"avg_pct": 80.0}}
    assert compute_trend_score(per_year) is None


def test_trend_clamped_to_unit_interval():
    """Extreme slopes don't escape [0, 100]."""
    # slope = +20/yr → would be 50 + 100 = 150 → clamp 100
    per_year = {
        "2022": {"avg_pct": 30.0},
        "2023": {"avg_pct": 50.0},
        "2024": {"avg_pct": 70.0},
    }
    assert compute_trend_score(per_year) == 100.0


def test_trend_skips_missing_avg():
    """Years with no avg_pct are silently dropped."""
    per_year = {
        "2022": {"avg_pct": 70.0},
        "2023": {"avg_pct": None},
        "2024": {"avg_pct": 80.0},
    }
    # Two points: (2022, 70) and (2024, 80) → slope = 5/yr → score 75
    assert compute_trend_score(per_year) == pytest.approx(75.0)
