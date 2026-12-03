"""Φ8 / workstream J.3 regression tests — eligibility filtering + audition discount.

The eligibility model splits two filter classes that v4 conflated:

1. Structural (binary, self-attestable): income / first-gen / language —
   drops the school from the access set entirely when the user fails.
2. Skill-gated (probabilistic): audition — multiplies p_admit by a
   user-configurable discount factor (default 0.25 per v4.1 base-rate
   prior).

These tests use synthetic AccessOption + EligibilityDB inputs so they
don't depend on pubschls/SABS being present on disk. Integration with
the access-set enumerator is covered separately in
`test_schools_access_set.py` once the eligibility DB exists in the
shared fixture path.
"""

from __future__ import annotations

import json

import pytest

from src.scoring.schools.access_set import AccessOption
from src.scoring.schools.eligibility import (
    DEFAULT_AUDITION_DISCOUNT,
    EligibilityDB,
    SchoolEligibility,
    UserSchoolEligibility,
    apply_eligibility,
    load_eligibility_db,
)


# ---------------------------------------------------------------------------
# Fixtures: small synthetic eligibility DB covering each filter class.

def _make_db() -> EligibilityDB:
    return EligibilityDB(
        by_cds={
            "00000000000001": SchoolEligibility(
                school_name="Preuss-like",
                cds="00000000000001",
                requires_income_restriction=True,
                requires_first_gen_college=True,
                has_sibling_priority=True,
            ),
            "00000000000002": SchoolEligibility(
                school_name="Immersion-like",
                cds="00000000000002",
                requires_language_proficiency=True,
            ),
            "00000000000003": SchoolEligibility(
                school_name="HTH-like",
                cds="00000000000003",
                has_sibling_priority=True,
            ),
        },
        by_name={
            "AuditionArts": SchoolEligibility(
                school_name="AuditionArts",
                requires_audition=True,
            ),
        },
        audition_base_rates={"AuditionArts": 0.30},
        audition_global_default=DEFAULT_AUDITION_DISCOUNT,
    )


def _opt(name: str, cds: str | None, p: float = 0.20) -> AccessOption:
    return AccessOption(
        school_name=name,
        cds=cds,
        tier="T4_charter",
        p_admit=p,
        distance_mi=5.0,
        district_name="Test District",
    )


# ---------------------------------------------------------------------------
# Loader behavior.

def test_load_eligibility_db_real_files():
    """The shipped curation files load without error and contain Preuss."""
    db = load_eligibility_db()
    # Don't insist on a specific count — file may grow over time — but
    # Preuss must be present and carry both structural flags.
    preuss = db.by_cds.get("37683383731189")
    assert preuss is not None, "Preuss CDS missing from curation file"
    assert preuss.requires_income_restriction is True
    assert preuss.requires_first_gen_college is True
    assert preuss.requires_audition is False


def test_load_eligibility_db_missing_files_returns_empty(tmp_path):
    """Missing curation files produce an empty DB, not a crash."""
    db = load_eligibility_db(
        eligibility_path=tmp_path / "nope.json",
        audition_rates_path=tmp_path / "also_nope.json",
    )
    assert db.by_cds == {}
    assert db.by_name == {}
    assert db.audition_global_default == DEFAULT_AUDITION_DISCOUNT


def test_load_eligibility_db_audition_global_default(tmp_path):
    """The _global_default key from the audition file overrides the constant."""
    p = tmp_path / "rates.json"
    p.write_text(json.dumps({"_global_default": 0.40, "by_name": {}}))
    db = load_eligibility_db(
        eligibility_path=tmp_path / "nope.json",
        audition_rates_path=p,
    )
    assert db.audition_global_default == 0.40


def test_load_eligibility_db_audition_per_school_rates(tmp_path):
    """Per-school by_name entries populate `audition_base_rates`.

    The dict is loaded but not yet consumed by apply_eligibility (see
    EligibilityDB docstring for the deferred-consumption status). This
    test pins the loader's behavior so the per-school dispatch can be
    wired up later without a data-pipeline change.
    """
    p = tmp_path / "rates.json"
    p.write_text(json.dumps({
        "_global_default": 0.25,
        "by_name": {
            "Coronado School of the Arts": 0.30,
            "San Diego SCPA": 0.25,
        },
    }))
    db = load_eligibility_db(
        eligibility_path=tmp_path / "nope.json",
        audition_rates_path=p,
    )
    assert db.audition_base_rates == {
        "Coronado School of the Arts": 0.30,
        "San Diego SCPA": 0.25,
    }


# ---------------------------------------------------------------------------
# Structural filters: dropped on failure, kept on pass.

def test_structural_income_failure_drops_school():
    """A user not income-eligible should not see Preuss-class schools."""
    db = _make_db()
    user = UserSchoolEligibility(
        income_restricted_eligible=False,
        first_gen_college_eligible=True,  # passes one but fails the other
    )
    opts = [_opt("Preuss-like", "00000000000001")]
    out = apply_eligibility(opts, db, user)
    assert out == [], "income-failing user should drop Preuss-like"


def test_structural_first_gen_failure_drops_school():
    db = _make_db()
    user = UserSchoolEligibility(
        income_restricted_eligible=True,
        first_gen_college_eligible=False,
    )
    opts = [_opt("Preuss-like", "00000000000001")]
    out = apply_eligibility(opts, db, user)
    assert out == [], "first-gen-failing user should drop Preuss-like"


def test_structural_both_pass_keeps_school():
    """A user who passes both structural filters keeps the school."""
    db = _make_db()
    user = UserSchoolEligibility(
        income_restricted_eligible=True,
        first_gen_college_eligible=True,
    )
    opts = [_opt("Preuss-like", "00000000000001", p=0.18)]
    out = apply_eligibility(opts, db, user)
    assert len(out) == 1
    assert out[0].p_admit == 0.18  # no discount applied
    assert "sibling-priority" in out[0].notes  # surfaced as metadata


def test_structural_language_failure_drops_school():
    db = _make_db()
    user = UserSchoolEligibility(language_immersion_eligible=False)
    opts = [_opt("Immersion-like", "00000000000002")]
    out = apply_eligibility(opts, db, user)
    assert out == []


def test_structural_language_default_passes():
    """Default language_immersion_eligible=True keeps the school."""
    db = _make_db()
    user = UserSchoolEligibility()  # all defaults — language=True
    opts = [_opt("Immersion-like", "00000000000002", p=0.25)]
    out = apply_eligibility(opts, db, user)
    assert len(out) == 1


def test_unknown_school_passes_through_unchanged():
    """A school not in the eligibility DB is kept as-is."""
    db = _make_db()
    user = UserSchoolEligibility()
    opts = [_opt("Unknown", "99999999999999", p=0.12)]
    out = apply_eligibility(opts, db, user)
    assert len(out) == 1
    assert out[0].p_admit == 0.12
    assert out[0].notes == ""


# ---------------------------------------------------------------------------
# Skill-gated audition: discount multiplies p_admit, does NOT drop.

def test_audition_discount_default_multiplies_padmit():
    """Default discount=0.25 reduces the calibrated p_admit accordingly."""
    db = _make_db()
    user = UserSchoolEligibility()  # default audition_skill_discount = 0.25
    opts = [_opt("AuditionArts", None, p=0.20)]
    out = apply_eligibility(opts, db, user)
    assert len(out) == 1
    assert out[0].p_admit == pytest.approx(0.20 * 0.25)
    assert "audition-discounted" in out[0].notes


def test_audition_discount_strong_portfolio_keeps_padmit():
    """discount=1.0 means audition treated as a sure thing for eligible users."""
    db = _make_db()
    user = UserSchoolEligibility(audition_skill_discount=1.0)
    opts = [_opt("AuditionArts", None, p=0.20)]
    out = apply_eligibility(opts, db, user)
    assert out[0].p_admit == pytest.approx(0.20)


def test_audition_discount_zero_acts_like_filter():
    """discount=0.0 means parent has decided audition is out — p_admit zero."""
    db = _make_db()
    user = UserSchoolEligibility(audition_skill_discount=0.0)
    opts = [_opt("AuditionArts", None, p=0.20)]
    out = apply_eligibility(opts, db, user)
    # The school remains in the access set but contributes nothing.
    assert len(out) == 1
    assert out[0].p_admit == 0.0


# ---------------------------------------------------------------------------
# Defense-in-depth: dataclass clamps invalid audition_skill_discount on construct.

def test_post_init_clamps_below_zero():
    """Direct construction with a negative discount clamps to 0.0."""
    u = UserSchoolEligibility(audition_skill_discount=-0.5)
    assert u.audition_skill_discount == 0.0


def test_post_init_clamps_above_one():
    """Direct construction with discount > 1.0 clamps to 1.0."""
    u = UserSchoolEligibility(audition_skill_discount=2.5)
    assert u.audition_skill_discount == 1.0


def test_post_init_in_range_unchanged():
    """Valid in-range discount passes through unchanged."""
    u = UserSchoolEligibility(audition_skill_discount=0.4)
    assert u.audition_skill_discount == 0.4


def test_post_init_handles_nan():
    """NaN audition_skill_discount falls back to the default 0.25."""
    import math
    u = UserSchoolEligibility(audition_skill_discount=math.nan)
    assert u.audition_skill_discount == 0.25


def test_post_init_accepts_in_range_int():
    """An int in [0, 1] passes through unchanged — int * float math
    produces the same downstream p_admit as float * float."""
    u = UserSchoolEligibility(audition_skill_discount=1)
    assert u.audition_skill_discount == 1


def test_post_init_handles_non_numeric():
    """Non-numeric (e.g., from a buggy caller) falls back to the default."""
    # Need to construct via Python attribute assignment since the
    # dataclass field is typed float — but Python doesn't enforce
    # types at runtime, so a string slips through and our __post_init__
    # catches it.
    u = UserSchoolEligibility(audition_skill_discount="bogus")  # type: ignore[arg-type]
    assert u.audition_skill_discount == 0.25


# ---------------------------------------------------------------------------
# Sibling priority is metadata-only, not a scoring lever.

def test_sibling_priority_is_metadata_only():
    """has_sibling_priority must not modify p_admit or filter the school."""
    db = _make_db()
    user = UserSchoolEligibility()
    opts = [_opt("HTH-like", "00000000000003", p=0.18)]
    out = apply_eligibility(opts, db, user)
    assert len(out) == 1
    assert out[0].p_admit == 0.18  # unchanged
    assert "sibling-priority" in out[0].notes  # but surfaced for visibility


# ---------------------------------------------------------------------------
# Integration with enumerate_access_set — exercises the keyword wiring.

def test_enumerate_access_set_accepts_eligibility_kwargs():
    """The `user_eligibility=...` keyword on enumerate_access_set wires through.

    Doesn't depend on pubschls being present (we pass an empty dict),
    so this is safe in CI without the data cache. The point is just
    that the kwarg is accepted and doesn't break the legacy path.
    """
    from src.scoring.schools.access_set import enumerate_access_set

    out = enumerate_access_set(
        lat=32.9, lon=-117.2,
        assigned_district="Test District",
        level="high",
        pubschls={},  # explicit empty — no schools, no options
        user_eligibility=UserSchoolEligibility(),
        eligibility_db=_make_db(),
    )
    assert out == []
