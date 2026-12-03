"""Pin: calc_overall_score uses user-aware school envelope when available.

Plan §G + §J.3 require that the user-aware filters (eligibility,
audition discount, lottery layer kill-switch) apply consistently to
both:
  - the visible "Schools" custom column (rendered from
    `custom_scores.school_envelope`), and
  - the "Overall" weighted score's "schools" sub-component.

Pre-fix, calc_overall_score always called calc_school_score (user-
blind path), so an audition-required magnet that user_scorer
filtered out of the "Schools" column would still contribute to the
Overall calculation — surprising the buyer.

These tests pin the corrected behavior: when custom_scores carries
school_envelope, calc_overall_score uses that value for the schools
sub-score; when absent, it falls back to calc_school_score.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from src.models.analysis import DogAnalysis, ListingAnalysis, ScamAnalysis
from src.models.listing import Listing
from src.pipeline.output.scoring import calc_overall_score


@pytest.fixture
def listing() -> Listing:
    return Listing(
        url="https://example.com/listing/x",
        address="123 Test St",
        city="Pine hills",
        title="Test",
        price=1_500_000,
        bedrooms=4,
        bathrooms=3,
        sqft=2500,
        latitude=33.29,
        longitude=-117.10,
    )


@pytest.fixture
def analysis() -> ListingAnalysis:
    return ListingAnalysis(
        dog=DogAnalysis(score=80, notes=""),
        aesthetics=70,
        value_score=50,
        scam=ScamAnalysis(is_scam=False, reason=""),
    )


def test_uses_custom_scores_school_envelope_when_provided(listing, analysis):
    """When custom_scores carries school_envelope, that value flows into
    the 'schools' sub-score (and therefore into Overall)."""
    custom_scores = {"school_envelope": 73}
    blind_score = 50  # legacy fallback — should NOT fire
    with (
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
        patch(
            "src.pipeline.output.scoring.calc_school_score",
            return_value=blind_score,
        ),
    ):
        result = calc_overall_score(
            listing,
            analysis,
            weights={"schools": 1.0},
            custom_scores=custom_scores,
        )
    assert result["schools"] == 73
    # Overall uses schools weight 1.0 → schools value is the overall
    assert result["overall"] == 73


def test_falls_back_to_calc_school_score_when_custom_scores_missing(listing, analysis):
    """No custom_scores → calc_school_score must fire (legacy path)."""
    with (
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
        patch(
            "src.pipeline.output.scoring.calc_school_score",
            return_value=42,
        ),
    ):
        result = calc_overall_score(
            listing,
            analysis,
            weights={"schools": 1.0},
            custom_scores=None,
        )
    assert result["schools"] == 42


def test_falls_back_when_custom_scores_envelope_is_none(listing, analysis):
    """custom_scores present but no school_envelope key → calc_school_score
    still fires. (Real scenario: user_scorer returned None envelope from
    boundary path and dropped the key.)"""
    with (
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
        patch(
            "src.pipeline.output.scoring.calc_school_score",
            return_value=55,
        ),
    ):
        result = calc_overall_score(
            listing,
            analysis,
            weights={"schools": 1.0},
            custom_scores={"school_floor": 60},  # other keys, but no envelope
        )
    assert result["schools"] == 55


def test_user_aware_envelope_overrides_higher_blind_score(listing, analysis):
    """When user_eligibility filtered a magnet (e.g., audition track is
    out), envelope drops below the user-blind score. The user-aware
    value should win."""
    custom_scores = {"school_envelope": 45}  # filtered down
    blind_score = 85  # what the user-blind path would have said
    with (
        patch("src.pipeline.output.scoring._get_caaspp", return_value={}),
        patch("src.pipeline.output.scoring._get_acgr", return_value=None),
        patch("src.pipeline.output.scoring._get_cgr", return_value=None),
        patch("src.pipeline.output.scoring._get_caaspp_trend", return_value=None),
        patch(
            "src.pipeline.output.scoring.calc_school_score",
            return_value=blind_score,
        ),
    ):
        result = calc_overall_score(
            listing,
            analysis,
            weights={"schools": 1.0},
            custom_scores=custom_scores,
        )
    assert result["schools"] == 45, (
        "User-aware school envelope must win — without this fix, the "
        "Overall calculation silently uses the unfiltered 85 while the "
        "Schools column shows 45, surprising the buyer."
    )
