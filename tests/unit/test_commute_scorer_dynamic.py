"""Tests for dynamic commute scoring."""

from src.scoring.commute_scorer import calc_commute_score_dynamic


def test_calc_commute_score_with_custom_destinations():
    """Should calculate weighted score from custom destinations."""
    commute_times = {
        "utc": {"minutes": 15, "miles": 8.0},
        "beach": {"minutes": 20, "miles": 10.0},
    }
    destinations = [
        {"name": "utc", "weight": 0.7},
        {"name": "beach", "weight": 0.3},
    ]

    score = calc_commute_score_dynamic(commute_times, destinations)

    assert score is not None
    assert 0 <= score <= 100
    # 15 min = 75 score, 20 min = 67 score (with poor_mins=60)
    # Weighted: 0.7*75 + 0.3*67 = 52.5 + 20.1 = 72.6
    assert 70 <= score <= 75


def test_calc_commute_score_missing_destination():
    """Should handle missing destinations gracefully."""
    commute_times = {
        "utc": {"minutes": 15, "miles": 8.0},
        # beach is missing
    }
    destinations = [
        {"name": "utc", "weight": 0.7},
        {"name": "beach", "weight": 0.3},
    ]

    score = calc_commute_score_dynamic(commute_times, destinations)

    # Should still calculate with available data (uses 50 for missing)
    assert score is not None


def test_calc_commute_score_empty_destinations():
    """Should return None with empty destinations."""
    commute_times = {"utc": {"minutes": 15, "miles": 8.0}}
    destinations = []

    score = calc_commute_score_dynamic(commute_times, destinations)

    assert score is None
