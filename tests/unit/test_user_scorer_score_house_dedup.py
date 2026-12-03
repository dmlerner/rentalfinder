"""Pin: calculate_custom_scores invokes score_house exactly once per listing.

Pre-refactor, _schools_to_score and _schools_to_details each invoked
score_house independently. calculate_custom_scores called both, so
every listing paid for two full SABS-lookup + access-set-enumeration
passes (~50-200ms each). On a 300-listing pipeline run this wasted
30-120s of wall-clock work.

This test pins the dedup: when calculate_custom_scores runs for one
listing, score_house must be called once — not twice.
"""
from __future__ import annotations

from unittest.mock import patch, MagicMock

import pytest

from src.scoring.user_scorer import UserScorer
from src.user_config import UserConfig


@pytest.fixture
def scorer():
    config = UserConfig(
        name="test_user",
        email="test@example.com",
        sheet_id="x",
        sheet_name="x",
    )
    return UserScorer(config)


def _fake_house_score():
    h = MagicMock()
    h.envelope_composite = 72.0
    h.confidence = "high"
    h.floor_composite = 65.0
    h.quality_E = h.quality_M = h.quality_H = None
    h.assigned_E = h.assigned_M = h.assigned_H = None
    h.top_hs_access = None
    h.to_flat_dict.return_value = {
        "school_envelope": 72.0,
        "school_floor": 65.0,
    }
    return h


def test_score_house_invoked_exactly_once_per_listing(scorer):
    """The headline + detail paths share one score_house result."""
    listing = {
        "latitude": 33.0,
        "longitude": -117.0,
        "description": "Test",
        "amenities": "",
        "schools_json": "[]",
    }
    fake_h = _fake_house_score()
    with (
        patch("src.scoring.schools.house.score_house", return_value=fake_h) as m,
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
    ):
        scorer.calculate_custom_scores(listing)
    assert m.call_count == 1, (
        f"score_house called {m.call_count} times for one listing — "
        "the dedup between _schools_to_score and _schools_to_details "
        "regressed. calculate_custom_scores must compute the "
        "HouseSchoolScore once and share it."
    )


def test_score_house_not_invoked_when_lat_lon_missing(scorer):
    """No coordinates → score_house must NOT fire (no boundary path)."""
    listing = {
        "description": "Test",
        "amenities": "",
        "schools_json": "[]",
        # No latitude/longitude
    }
    with (
        patch("src.scoring.schools.house.score_house") as m,
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
    ):
        scorer.calculate_custom_scores(listing)
    assert m.call_count == 0, (
        f"score_house called {m.call_count} times for a listing without "
        "coordinates — the boundary path should short-circuit."
    )


def test_schools_to_score_with_supplied_house_score_skips_score_house(scorer):
    """When _schools_to_score is called with a pre-computed house_score,
    it must not invoke score_house again."""
    listing = {"latitude": 33.0, "longitude": -117.0, "schools_json": "[]"}
    fake_h = _fake_house_score()
    with (
        patch("src.scoring.schools.house.score_house") as m,
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
    ):
        result = scorer._schools_to_score(listing, house_score=fake_h)
    assert m.call_count == 0
    assert result == 72


def test_schools_to_details_with_supplied_house_score_skips_score_house(scorer):
    """When _schools_to_details is called with a pre-computed house_score,
    it must not invoke score_house again."""
    listing = {"latitude": 33.0, "longitude": -117.0}
    fake_h = _fake_house_score()
    with (
        patch("src.scoring.schools.house.score_house") as m,
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
    ):
        result = scorer._schools_to_details(listing, house_score=fake_h)
    assert m.call_count == 0
    assert result is not None
    assert "school_envelope" in result
