"""End-to-end test for per-user commute destinations."""

from src.user_config import load_user_config
from src.pipeline.output.scoring import calc_overall_score
from src.models.listing import Listing


def test_alex_work_commute_scores():
    """Alex's listings should score based on work commute."""
    config = load_user_config("alex")

    listing = Listing(
        url="https://example.com/test_alex_work",
        address="123 Test St",
        city="San Diego",
        price=650000,
        listing_mode="buy",
        commute_times={"work": {"minutes": 12, "miles": 6.0}},
    )

    scores = calc_overall_score(
        listing=listing,
        analysis=None,
        commute_destinations=config.commute_destinations,
    )

    # 12 min commute should score well (80+)
    # Formula: 100 * (1 - 12/60) = 80
    assert scores["commute"] >= 80


def test_dana_multi_destination_commute():
    """Dana's listings should score based on work/oakdale/alex weighted."""
    config = load_user_config("dana")

    listing = Listing(
        url="https://example.com/test_dana_multi",
        address="456 Test Ave",
        city="Riverton",
        price=2000,
        commute_times={
            "work": {"minutes": 20, "miles": 12.0},
            "oakdale": {"minutes": 15, "miles": 10.0},
            "alex": {"minutes": 30, "miles": 18.0},
        },
    )

    scores = calc_overall_score(
        listing=listing,
        analysis=None,
        commute_destinations=config.commute_destinations,
    )

    # Expected:
    # work: 20 mins -> 100 * (1 - 20/60) = 66.7, weight 0.6
    # oakdale: 15 mins -> 100 * (1 - 15/60) = 75, weight 0.3
    # alex: 30 mins -> 100 * (1 - 30/60) = 50, weight 0.1
    # Weighted: 66.7 * 0.6 + 75 * 0.3 + 50 * 0.1 = 40 + 22.5 + 5 = 67.5
    assert scores["commute"] is not None
    assert 50 <= scores["commute"] <= 80
