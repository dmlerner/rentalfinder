"""Φ17 / workstream F.3 — elementary top-quartile (Standard Exceeded) ceiling.

The CAASPP loader now exposes ELA / Math 'Standard Exceeded' % alongside
the legacy met-or-above. `top_quartile_score()` averages them. `quality.py`
consumes the result as the elementary ceiling signal. This file covers
both: parser correctness on synthetic + fixture data, and quality.py
wiring on real SD-county schools we expect to be top-quartile-heavy.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.scoring.caaspp_loader import (
    CACHE_SCHEMA_VERSION,
    top_quartile_score,
    proficiency_score,
)

CAASPP_ZIP = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")
CAASPP_CACHE = Path(".school_data_cache/caaspp_parsed.json")
_have_caaspp = CAASPP_ZIP.exists() or CAASPP_CACHE.exists()


# ---------------------------------------------------------------------------
# Pure-function tests (no data files needed).

def test_top_quartile_returns_none_when_both_missing():
    assert top_quartile_score({}) is None
    assert top_quartile_score({"ela_exceeded_pct": None, "math_exceeded_pct": None}) is None


def test_top_quartile_falls_back_to_single_signal():
    """When one side is missing, the other carries through."""
    only_ela = top_quartile_score({"ela_exceeded_pct": 40.0})
    assert only_ela == 40.0
    only_math = top_quartile_score({"math_exceeded_pct": 60.0})
    assert only_math == 60.0


def test_top_quartile_averages_both():
    out = top_quartile_score({"ela_exceeded_pct": 30.0, "math_exceeded_pct": 60.0})
    assert out == pytest.approx(45.0)


def test_top_quartile_distinct_from_proficiency():
    """A school can be 90% proficient but only 30% top-quartile.

    This is the signal v4 / F.3 is built around: distinguishing
    schools where 'strong students excel' from schools where merely
    'proficient' is the ceiling.
    """
    rec = {
        "ela_pct": 90.0, "math_pct": 90.0,
        "ela_exceeded_pct": 30.0, "math_exceeded_pct": 30.0,
    }
    assert proficiency_score(rec) == 90.0
    assert top_quartile_score(rec) == 30.0


def test_cache_schema_version_constant_present():
    """A regression guard so future cache-schema bumps are intentional."""
    assert CACHE_SCHEMA_VERSION >= 2


# ---------------------------------------------------------------------------
# Real-data integration — the parsed cache must include the new fields.

@pytest.mark.skipif(not _have_caaspp, reason="CAASPP data files not on disk")
def test_loaded_records_have_new_fields():
    """Every parsed record must carry the Φ17 ceiling fields, not just floor."""
    from src.scoring.caaspp_loader import load_caaspp
    data = load_caaspp()
    sample = next(iter(data.values()))
    assert "ela_exceeded_pct" in sample
    assert "math_exceeded_pct" in sample


@pytest.mark.skipif(not _have_caaspp, reason="CAASPP data files not on disk")
def test_high_quartile_school_scores_high():
    """A known elite ES (Carmel Creek, Del Mar Union) has high top-quartile."""
    from src.scoring.caaspp_loader import load_caaspp, lookup_school
    data = load_caaspp()
    rec = lookup_school(data, "Carmel Creek Elementary")
    if rec is None:
        pytest.skip("Carmel Creek not in fixture")
    tq = top_quartile_score(rec)
    assert tq is not None
    assert tq >= 60.0, f"Expected Carmel Creek top-quartile ≥60, got {tq}"


# ---------------------------------------------------------------------------
# quality.py — elementary ceiling now exists.

@pytest.mark.skipif(not _have_caaspp, reason="CAASPP data files not on disk")
def test_elementary_quality_has_ceiling():
    """ES `score_school` returns a non-None ceiling backed by top-quartile."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.schools.quality import score_school

    caaspp = load_caaspp()
    q = score_school(
        "Carmel Creek Elementary",
        "elementary",
        caaspp=caaspp,
        acgr=None,
        cgr=None,
    )
    assert q.ceiling is not None, "ES ceiling should be populated after Φ17"
    assert q.caaspp_top_quartile_pct is not None
    # Ceiling should equal the top-quartile blend (weight 1.0 today).
    assert q.ceiling == pytest.approx(q.caaspp_top_quartile_pct)
    # Composite weight shifts: with floor=floor and ceiling=top-q, the
    # composite must lie between them.
    assert q.composite is not None
    lo = min(q.floor, q.ceiling)
    hi = max(q.floor, q.ceiling)
    assert lo - 0.01 <= q.composite <= hi + 0.01


@pytest.mark.skipif(not _have_caaspp, reason="CAASPP data files not on disk")
def test_middle_school_quality_still_floor_only():
    """MS continues to have no ceiling until Φ12 / F.2 lands."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.schools.quality import score_school

    caaspp = load_caaspp()
    q = score_school(
        "Black Mountain Middle",
        "middle",
        caaspp=caaspp,
        acgr=None,
        cgr=None,
    )
    # MS ceiling stays None — Φ17 is ES-only.
    assert q.ceiling is None
    # But the diagnostic top-quartile field is still populated for
    # transparency.
    assert q.caaspp_top_quartile_pct is not None
    assert q.composite == pytest.approx(q.floor)


@pytest.mark.skipif(not _have_caaspp, reason="CAASPP data files not on disk")
def test_high_school_ceiling_unaffected():
    """HS ceiling continues to use 4-yr / UC+CSU rates, not top-quartile."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.schools.quality import score_school

    caaspp = load_caaspp()
    try:
        acgr = load_acgr()
        cgr = load_cgr()
    except FileNotFoundError:
        pytest.skip("ACGR / CGR data files missing")
    q = score_school(
        "Canyon Crest Academy",
        "high",
        caaspp=caaspp,
        acgr=acgr,
        cgr=cgr,
    )
    # HS ceiling exists from F (4-yr rate); it should NOT collapse to
    # top-quartile.
    assert q.ceiling is not None
    # Sanity: top-quartile and ceiling are different signals at HS level.
    if q.caaspp_top_quartile_pct is not None:
        assert q.ceiling != q.caaspp_top_quartile_pct or q.ceiling > 50.0
