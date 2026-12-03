"""Tests for commute scoring in output phase."""

from src.pipeline.output.scoring import calc_overall_score
from src.models.listing import Listing


def test_overall_score_uses_commute_destinations():
    """Overall score should use user's commute_destinations."""
    listing = Listing(
        url="https://example.com/test123",
        address="123 Test St",
        city="Test City",
        price=2000,
        commute_times={"utc": {"minutes": 15, "miles": 8.0}},
    )

    commute_destinations = [
        {"name": "utc", "weight": 1.0},
    ]

    scores = calc_overall_score(
        listing=listing,
        analysis=None,
        commute_destinations=commute_destinations,
    )

    assert "commute" in scores
    assert scores["commute"] is not None
    assert scores["commute"] > 50  # 15 min is a good commute
