"""Pin: pipeline/output/scoring.calc_school_score returns boundary envelope at any confidence.

Twin to tests/unit/test_user_scorer_school_fallback.py — same
acceptance criterion (§Coverage: "No silent legacy fallbacks; any
fallback is marked school_confidence='low' and surfaced in the
SchoolConf column"), different call site.

A previous version of calc_school_score gated on
`h.confidence == "high"` and silently fell through to the legacy
GreatSchools path for "low" / "ambiguous" results. These tests pin
the corrected behavior on the listing-pipeline path.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from src.models.listing import Listing


class _FakeHouseScore:
    """Stand-in for HouseSchoolScore — only envelope_composite is read
    by calc_school_score."""

    def __init__(self, envelope: float | None, confidence: str):
        self.envelope_composite = envelope
        self.confidence = confidence


def _listing_with_coords() -> Listing:
    return Listing(
        url="https://example.com/listing/123",
        address="123 Test St",
        city="Bonsall",
        title="Test",
        price=1_200_000,
        bedrooms=3,
        bathrooms=2,
        sqft=2000,
        latitude=33.29,
        longitude=-117.22,
    )


@pytest.mark.parametrize("confidence,envelope,expected", [
    ("high",      72.4, 72),
    ("low",       58.6, 59),   # Φ14 inferred path — must surface
    ("ambiguous", 65.1, 65),   # §J.1 overlay-conflict unresolved
])
def test_returns_envelope_at_any_confidence(confidence, envelope, expected):
    from src.pipeline.output.scoring import calc_school_score

    fake = _FakeHouseScore(envelope=envelope, confidence=confidence)
    legacy_sentinel = 99  # if legacy fires, the test catches it
    with (
        patch("src.scoring.schools.house.score_house", return_value=fake),
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
        patch(
            "src.scoring.school_scorer.score_listing_schools",
            return_value=legacy_sentinel,
        ),
    ):
        result = calc_school_score(_listing_with_coords())
    assert result == expected, (
        f"For confidence={confidence!r}, expected boundary envelope "
        f"({expected}); got {result}. The legacy path should NEVER fire "
        f"when boundary envelope is non-None — that would be the 'silent "
        f"legacy fallback' the plan §Coverage forbids."
    )


def test_legacy_fires_when_boundary_envelope_none():
    from src.pipeline.output.scoring import calc_school_score

    fake = _FakeHouseScore(envelope=None, confidence="uncovered")
    with (
        patch("src.scoring.schools.house.score_house", return_value=fake),
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
        patch(
            "src.scoring.school_scorer.score_listing_schools",
            return_value=42,
        ),
    ):
        result = calc_school_score(_listing_with_coords())
    assert result == 42


def test_legacy_fires_when_lat_lon_missing():
    from src.pipeline.output.scoring import calc_school_score

    listing = Listing(
        url="https://example.com/listing/x",
        address="?",
        city="?",
        title="Test",
        price=1000,
        bedrooms=1,
        bathrooms=1,
        sqft=500,
        latitude=None,
        longitude=None,
    )
    with (
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
        patch(
            "src.scoring.school_scorer.score_listing_schools",
            return_value=33,
        ),
    ):
        result = calc_school_score(listing)
    assert result == 33


def test_legacy_fires_on_filenotfound():
    """SABS missing on disk → FileNotFoundError → legacy."""
    from src.pipeline.output.scoring import calc_school_score

    with (
        patch(
            "src.scoring.schools.house.score_house",
            side_effect=FileNotFoundError("SABS missing"),
        ),
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
        patch(
            "src.scoring.school_scorer.score_listing_schools",
            return_value=44,
        ),
    ):
        result = calc_school_score(_listing_with_coords())
    assert result == 44
