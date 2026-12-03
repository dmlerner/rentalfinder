"""Tests for the audition_skill_discount range validation.

Per the v4.1 plan §J.3, this factor is a probability-like multiplier
in [0.0, 1.0]. Out-of-range values (e.g., a typo'd 2.5 or a misread
spec saying 50% as 50) would silently produce wrong envelopes — the
clamp prevents that.
"""

from __future__ import annotations

import logging

from src.user_config import (
    UserConfig,
    _clamp_audition_discount,
    _parse_school_eligibility,
    user_school_eligibility,
)


def test_clamp_returns_in_range_values_unchanged():
    assert _clamp_audition_discount(0.0) == 0.0
    assert _clamp_audition_discount(0.25) == 0.25
    assert _clamp_audition_discount(0.5) == 0.5
    assert _clamp_audition_discount(1.0) == 1.0


def test_clamp_lower_bound(caplog):
    with caplog.at_level(logging.WARNING):
        out = _clamp_audition_discount(-0.5)
    assert out == 0.0
    assert any("below valid range" in r.message for r in caplog.records)


def test_clamp_upper_bound(caplog):
    """A typo'd 2.5 (operator meant 0.25) gets clamped to 1.0 with warning."""
    with caplog.at_level(logging.WARNING):
        out = _clamp_audition_discount(2.5)
    assert out == 1.0
    assert any("above valid range" in r.message for r in caplog.records)


def test_clamp_handles_string_input():
    """YAML may produce a string for an unquoted decimal — float() coerces."""
    assert _clamp_audition_discount("0.5") == 0.5


def test_clamp_non_numeric_falls_back_to_default(caplog):
    """Garbage input falls back to the 0.25 default instead of crashing."""
    with caplog.at_level(logging.WARNING):
        out = _clamp_audition_discount("not a number")
    assert out == 0.25
    assert any("non-numeric" in r.message for r in caplog.records)


def test_clamp_handles_none():
    """None input falls back to the 0.25 default."""
    assert _clamp_audition_discount(None) == 0.25


def test_parse_school_eligibility_clamps_out_of_range():
    """The YAML parser applies the clamp during read."""
    out = _parse_school_eligibility({
        "eligibility": {"audition_skill_discount": 1.5},
    })
    assert out["audition_skill_discount"] == 1.0


def test_user_school_eligibility_dataclass_clamps():
    """The UserConfig → UserSchoolEligibility translation applies the clamp."""
    cfg = UserConfig(
        name="T", email="", sheet_id="x",
        school_eligibility={"audition_skill_discount": -0.3},
    )
    profile = user_school_eligibility(cfg)
    assert profile.audition_skill_discount == 0.0


def test_clamp_preserves_boundary_values():
    """Exact 0.0 and 1.0 are valid and not clamped."""
    out = _parse_school_eligibility({
        "eligibility": {"audition_skill_discount": 0.0},
    })
    assert out["audition_skill_discount"] == 0.0
    out = _parse_school_eligibility({
        "eligibility": {"audition_skill_discount": 1.0},
    })
    assert out["audition_skill_discount"] == 1.0


# ---------------------------------------------------------------------------
# UserScorer._user_eligibility — config → eligibility-dataclass threading.
#
# Parallel to test_userscorer_threads_killswitch_from_config in the
# killswitch test file: verifies the kill-switch wiring; this verifies
# the eligibility wiring.


def test_userscorer_user_eligibility_returns_dataclass_from_config():
    """Custom school_eligibility config produces a UserSchoolEligibility
    dataclass with matching field values."""
    from src.scoring.schools.eligibility import UserSchoolEligibility
    from src.scoring.user_scorer import UserScorer

    cfg = UserConfig(
        name="T", email="", sheet_id="x",
        school_eligibility={
            "income_restricted_eligible": True,
            "first_gen_college_eligible": True,
            "language_immersion_eligible": False,
            "audition_skill_discount": 0.6,
        },
    )
    profile = UserScorer(cfg)._user_eligibility()
    assert isinstance(profile, UserSchoolEligibility)
    assert profile.income_restricted_eligible is True
    assert profile.first_gen_college_eligible is True
    assert profile.language_immersion_eligible is False
    assert profile.audition_skill_discount == 0.6


def test_userscorer_user_eligibility_defaults_to_no_information_buyer():
    """Default UserConfig produces the v4.1 no-information-buyer profile."""
    from src.scoring.user_scorer import UserScorer

    cfg = UserConfig(name="T", email="", sheet_id="x")
    profile = UserScorer(cfg)._user_eligibility()
    assert profile is not None
    # v4.1 defaults: income/first-gen False, language True, audition 0.25.
    assert profile.income_restricted_eligible is False
    assert profile.first_gen_college_eligible is False
    assert profile.language_immersion_eligible is True
    assert profile.audition_skill_discount == 0.25


def test_userscorer_user_eligibility_caches_result():
    """Repeated calls return the same dataclass instance (lazy cache)."""
    from src.scoring.user_scorer import UserScorer

    cfg = UserConfig(name="T", email="", sheet_id="x")
    scorer = UserScorer(cfg)
    first = scorer._user_eligibility()
    second = scorer._user_eligibility()
    assert first is second  # cached identity, not just equality
