"""Pin: _schools_to_score returns boundary envelope at ANY confidence level.

The plan's §Coverage acceptance criterion says explicitly:
"No silent legacy fallbacks (any fallback is marked
school_confidence = 'low' and surfaced in the SchoolConf column)."

A previous version of `_schools_to_score` gated on
`h.confidence == "high"` and silently fell through to the legacy
GreatSchools path for "low" / "ambiguous" results, defeating Φ14's
100% SD-county coverage guarantee. These tests pin the corrected
behavior: the boundary envelope is returned at any confidence, and
the SchoolConf column (set elsewhere) surfaces the actual confidence
so the buyer can downweight low-confidence rows.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from src.scoring.user_scorer import UserScorer


class _FakeQuality:
    """Minimal SchoolQuality stand-in — only fields _schools_to_score reads
    via score_house are envelope_composite + confidence on the parent."""
    composite = 60.0
    floor = 55.0


class _FakeHouseScore:
    """Stand-in for HouseSchoolScore."""

    def __init__(self, envelope: float | None, confidence: str):
        self.envelope_composite = envelope
        self.confidence = confidence
        self.floor_composite = envelope
        self.quality_E = self.quality_M = self.quality_H = None
        self.assigned_E = self.assigned_M = self.assigned_H = None
        self.top_hs_access = None


@pytest.fixture
def scorer():
    from src.user_config import UserConfig
    config = UserConfig(
        name="test_user",
        email="test@example.com",
        sheet_id="x",
        sheet_name="x",
        scoring_weights={},
    )
    return UserScorer(config)


def _listing_with_coords():
    return {"latitude": 33.0, "longitude": -117.0, "schools_json": "[]"}


@pytest.mark.parametrize("confidence,envelope,expected", [
    ("high",      72.4, 72),
    ("low",       58.6, 59),   # Φ14 inferred — must NOT fall through to legacy
    ("ambiguous", 65.1, 65),   # §J.1 unresolved overlay — return envelope, mark conf
])
def test_returns_envelope_at_any_confidence(scorer, confidence, envelope, expected):
    fake = _FakeHouseScore(envelope=envelope, confidence=confidence)
    legacy_score = 99  # if legacy fires, this would surface — assert it doesn't
    with (
        patch("src.scoring.schools.house.score_house", return_value=fake),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch("src.scoring.user_scorer.score_listing_schools", return_value=legacy_score),
    ):
        result = scorer._schools_to_score(_listing_with_coords())
    assert result == expected, (
        f"For confidence={confidence!r}, expected boundary envelope "
        f"({expected}); got {result}. The legacy path should NEVER fire "
        f"when boundary envelope is non-None — that would be the 'silent "
        f"legacy fallback' the plan §Coverage forbids."
    )


def test_falls_back_to_legacy_when_boundary_envelope_none(scorer):
    """When the boundary scorer returns None envelope, the legacy path
    is the only signal we have — it's the ONLY case where falling
    through to legacy is correct."""
    fake = _FakeHouseScore(envelope=None, confidence="uncovered")
    with (
        patch("src.scoring.schools.house.score_house", return_value=fake),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch(
            "src.scoring.user_scorer.score_listing_schools",
            return_value=42,
        ),
    ):
        result = scorer._schools_to_score(_listing_with_coords())
    assert result == 42, (
        "When boundary envelope is None, the legacy path is the only "
        "signal; it should fire and surface its score."
    )


def test_falls_back_when_lat_lon_missing(scorer):
    """No coordinates → can't even attempt boundary path → legacy."""
    listing = {"schools_json": "[]"}  # no latitude/longitude
    with (
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch(
            "src.scoring.user_scorer.score_listing_schools",
            return_value=33,
        ),
    ):
        result = scorer._schools_to_score(listing)
    assert result == 33


def test_falls_back_on_filenotfound(scorer):
    """SABS missing on disk → FileNotFoundError → legacy."""
    with (
        patch(
            "src.scoring.schools.house.score_house",
            side_effect=FileNotFoundError("SABS missing"),
        ),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch(
            "src.scoring.user_scorer.score_listing_schools",
            return_value=44,
        ),
    ):
        result = scorer._schools_to_score(_listing_with_coords())
    assert result == 44
