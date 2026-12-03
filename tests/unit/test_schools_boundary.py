"""Smoke tests for boundary-based school assignment + composite scoring.

These run against the real SABS GeoPackage and CDE data files on disk;
they're skipped if those aren't present so the test suite stays portable.
"""

from __future__ import annotations
from pathlib import Path

import pytest
from tests._school_data_helpers import school_data_loadable

SABS_GPKG = Path(".school_data_cache/boundary/sd_county_sabs.gpkg")
CAASPP = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")
ACGR = Path(".school_data_cache/acgr24.txt")
CGR = Path(".school_data_cache/cgr12mo23.txt")

_have_data = school_data_loadable(*[SABS_GPKG, CAASPP, ACGR, CGR])

pytestmark = pytest.mark.skipif(
    not SABS_GPKG.exists(),
    reason="SABS boundary data not present on disk",
)


def test_assignment_carmel_valley_address():
    """A Carmel Valley address should resolve to Carmel Valley + Torrey Pines."""
    from src.scoring.schools.boundary import assign_schools

    # a Carmel Valley address — actual coords
    r = assign_schools(lat=32.9281, lon=-117.19765)
    assert r["elementary"].confidence == "high"
    assert r["middle"].confidence == "high"
    assert r["high"].confidence == "high"
    assert "Carmel Valley" in (r["middle"].school_name or "")
    assert "Torrey Pines" in (r["high"].school_name or "")


def test_assignment_4s_ranch_address():
    """A 4S Ranch address should resolve to Del Norte HS (Poway USD)."""
    from src.scoring.schools.boundary import assign_schools

    # a 4S Ranch address (4S Ranch, 92127)
    r = assign_schools(lat=33.03445, lon=-117.10952)
    assert r["high"].confidence == "high"
    assert "Del Norte" in (r["high"].school_name or "")
    assert "Poway" in (r["high"].district_name or "")


def test_assignment_uncovered_returns_low_confidence():
    """An address far outside any SABS polygon returns 'uncovered'."""
    from src.scoring.schools.boundary import assign_schools

    # Middle of the ocean off San Diego — outside all attendance polygons.
    r = assign_schools(lat=32.5, lon=-118.5)
    assert r["elementary"].confidence == "uncovered"
    assert r["middle"].confidence == "uncovered"
    assert r["high"].confidence == "uncovered"
    assert r["elementary"].school_name is None


@pytest.mark.skipif(not _have_data, reason="CDE data files not all present")
def test_self_intersecting_sabs_polygons_repaired_via_buffer_zero():
    """SD-county SABS has 4 polygons with ring self-intersections —
    Farb Middle, De Portola Middle, Serra High (all SDUSD, sharing a
    self-intersection point at (32.8413, -117.0973) in Tierrasanta),
    plus Feaster (Mae L.) Charter (Chula Vista Elementary). Pre-fix,
    the loader dropped these on the `is_valid` filter, so Tierrasanta-
    area addresses zoned to Serra High/Farb Middle/De Portola Middle
    silently resolved as 'uncovered' and fell through to Φ14 inference.

    Post-fix: buffer(0) repairs the rings; the polygons stay in the
    dataset and contain the same point set modulo the degenerate
    intersection. An address at the self-intersection point now
    correctly resolves to its zoned schools."""
    from src.scoring.schools.boundary import _load_boundaries, assign_schools, DEFAULT_GPKG

    # Force a fresh load so the buffer(0) repair runs.
    _load_boundaries.cache_clear()
    gdf = _load_boundaries(DEFAULT_GPKG)

    # Post-fix invariant: no invalid geometries remain in the loaded dataset.
    n_invalid = int((~gdf.geometry.is_valid).sum())
    assert n_invalid == 0, (
        f"After buffer(0) repair, {n_invalid} polygons remain invalid. "
        f"Self-intersection repair didn't cover all cases — investigate."
    )

    # End-to-end: the Tierrasanta self-intersection point now resolves
    # to its three real schools (pre-fix all 3 levels showed 'uncovered').
    a = assign_schools(32.8413, -117.0973)
    assert a["middle"].school_name in ("Farb Middle", "De Portola Middle"), (
        f"Tierrasanta self-intersection MS should resolve to Farb or "
        f"De Portola Middle (J.1 multi-hit picks one), got "
        f"{a['middle'].school_name!r}"
    )
    assert a["middle"].confidence == "high"
    assert a["high"].school_name == "Serra High", (
        f"Tierrasanta self-intersection HS should resolve to Serra High, "
        f"got {a['high'].school_name!r}"
    )
    assert a["high"].confidence == "high"


@pytest.mark.skipif(not _have_data, reason="CDE data files not all present")
def test_ambiguous_assignment_preserves_district(monkeypatch):
    """When SABS multi-hit resolution returns None (J.1 4-step rule
    can't pick a unique winner among overlapping polygons), the
    AssignedSchool keeps confidence='ambiguous' but the district_name
    should be preserved when all hit polygons share one. Without
    district preservation, score_house drops T2 enumeration for the
    ambiguous level because `enumerate_access_set(assigned_district=
    None, ...)` skips the in-district loop — silently killing the
    lottery-layer contribution for an otherwise-enumerable district.

    Audit (100 random SD-county points) showed 0 cross-district
    multi-hits, so this preserve-when-unanimous path is safe in
    today's data; the safeguard makes the code robust to future
    Φ9 published-boundary overlays that might produce ambiguity."""
    from src.scoring.schools import boundary as boundary_mod
    from src.scoring.schools.boundary import assign_schools

    # Force _resolve_multi_hit to always return None, simulating an
    # actually-unresolvable case.
    monkeypatch.setattr(boundary_mod, "_resolve_multi_hit", lambda hits, level: None)
    # Pick a Pauma area address that we know has multi-hit elementary
    # (verified by direct query: Pauma Elementary + Valley Center
    # Primary both contain (39.2628, -104.8233), same district
    # "Valley Center-Pauma Unified").
    r = assign_schools(lat=39.2628, lon=-104.8233)
    es = r["elementary"]
    assert es.confidence == "ambiguous"
    assert es.school_name is None  # ambiguous → no specific school
    assert es.district_name == "Valley Center-Pauma Unified", (
        f"District should be preserved when multi-hit polygons share one. "
        f"Got district_name={es.district_name!r}."
    )


@pytest.mark.skipif(not _have_data, reason="CDE data files not all present")
def test_unassigned_sabs_polygon_treated_as_uncovered():
    """SABS uses 'Unassigned' (with ncessch sentinels 99991/99993) as a
    placeholder for areas inside a district that aren't zoned to any
    specific school. 22 such polygons exist in SD county. Pre-fix,
    score_house returned `school_name='Unassigned'` with
    confidence='high' — misleading downstream audit / sheet output.
    Post-fix: confidence='uncovered' so Φ14 nearest-school inference
    fills in a real neighbor school at low confidence."""
    from src.scoring.schools.boundary import assign_schools

    # Centroid of an 'Unassigned' polygon in Carlsbad USD (an
    # off-residential area inside the district boundary).
    r = assign_schools(lat=33.1161, lon=-117.3619)
    # All three levels should resolve to "uncovered" (NOT "high"
    # with school_name="Unassigned").
    for level in ("elementary", "middle", "high"):
        assert r[level].school_name != "Unassigned", (
            f"{level}: SABS 'Unassigned' polygon must not surface as "
            f"the assigned school_name. Got: {r[level].school_name!r}"
        )
        assert r[level].confidence == "uncovered", (
            f"{level}: SABS 'Unassigned' polygon must downgrade "
            f"confidence to 'uncovered' so Φ14 inference can fill in "
            f"a real school. Got: {r[level].confidence!r}"
        )


@pytest.mark.skipif(not _have_data, reason="CDE data files not all present")
def test_score_house_demotes_stale_sabs_roster_school():
    """SABS is frozen at the 2015-16 roster; 15 SD-county SABS-zoned
    schools have since closed / been renamed without preserving their
    NCES ID (Beaumont Elementary in Vista USD, Rancho Minerva Middle
    in Vista USD, Logan K-8 / San Diego International Studies in
    SDUSD, etc.). Pre-fix, score_house surfaced these closed-school
    names as confidence='high' assignments with no quality data —
    the audit output showed a nonexistent school.

    Post-fix: score_house demotes any SABS-high assignment whose
    ncessch can't be resolved against current pubschls, then Φ14
    nearest-school inference fills in a current-roster school at
    confidence='low'. District name is preserved through the
    demotion so access_set's T2 in-district enumeration still works.

    Test fixture: representative point inside the Beaumont Elementary
    (closed) SABS polygon in Vista USD. Both the elementary
    (Beaumont, stale) and middle (Rancho Minerva, stale) levels
    should demote → Φ14-infer to current-roster Vista USD schools.
    The high level (Vista High) is current-roster and should pass
    through at confidence='high'."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.schools.house import score_house

    caaspp = load_caaspp()
    acgr = load_acgr()
    cgr = load_cgr()

    # Representative point inside Beaumont Elementary's SABS polygon
    # (Vista Unified). Pre-fix: assigned_E.school_name == "Beaumont
    # Elementary" with confidence='high' but no quality data.
    h = score_house(lat=33.201397, lon=-117.228779,
                    caaspp=caaspp, acgr=acgr, cgr=cgr)

    # Elementary: stale-SABS demotion → Φ14 → current Vista USD ES
    assert h.assigned_E.school_name != "Beaumont Elementary", (
        f"Stale-SABS school 'Beaumont Elementary' surfaced as the "
        f"assigned name. score_house should demote it and Φ14-infer "
        f"a current-roster replacement. Got: "
        f"{h.assigned_E.school_name!r}"
    )
    assert h.assigned_E.confidence == "low", (
        f"Demoted-then-inferred school should have confidence='low' "
        f"(Φ14 nearest-school path). Got: {h.assigned_E.confidence!r}"
    )
    assert h.assigned_E.district_name == "Vista Unified", (
        f"District name must survive the demotion → infer round-trip "
        f"so T2 in-district enumeration still works. Got: "
        f"{h.assigned_E.district_name!r}"
    )

    # Middle: Rancho Minerva Middle is also stale at this address
    assert h.assigned_M.school_name != "Rancho Minerva Middle", (
        f"Stale-SABS school 'Rancho Minerva Middle' surfaced as the "
        f"assigned name. Got: {h.assigned_M.school_name!r}"
    )
    assert h.assigned_M.confidence == "low"
    assert h.assigned_M.district_name == "Vista Unified"

    # High: Vista High is current-roster, should pass through clean
    assert h.assigned_H.school_name == "Vista High"
    assert h.assigned_H.confidence == "high"

    # House-level confidence rolls up to 'low' because at least one
    # level was Φ14-inferred (per rollup_confidence priority).
    assert h.confidence == "low"

    # Floor / envelope still computable — Φ14 inference path provides
    # a real composite even when SABS-roster is stale.
    assert h.floor_composite is not None
    assert h.envelope_composite is not None
    assert h.envelope_composite >= h.floor_composite, (
        "envelope < floor — T1-honored baseline invariant violated"
    )


@pytest.mark.skipif(not _have_data, reason="CDE data files not all present")
def test_score_house_full_stack_carmel_valley():
    """End-to-end: a Carmel Valley address → high composite score."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.schools.house import score_house

    caaspp = load_caaspp()
    acgr = load_acgr()
    cgr = load_cgr()

    h = score_house(lat=32.9281, lon=-117.19765, caaspp=caaspp, acgr=acgr, cgr=cgr)
    assert h.confidence == "high"
    assert h.assigned_H is not None
    assert "Torrey Pines" in (h.assigned_H.school_name or "")
    assert h.floor_composite is not None
    assert h.floor_composite >= 70  # strong cluster
    assert h.envelope_composite is not None
    # HS ceiling (4yr college rate) should be populated
    assert h.quality_H.four_year_college_rate is not None
    assert h.quality_H.four_year_college_rate >= 70  # Torrey Pines ≈ 79%


@pytest.mark.skipif(not _have_data, reason="CDE data files not all present")
def test_score_house_full_stack_springfield():
    """An Springfield city address (Springfield HS cluster) → moderate score."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.schools.house import score_house

    caaspp = load_caaspp()
    acgr = load_acgr()
    cgr = load_cgr()

    h = score_house(lat=33.142307, lon=-117.09087, caaspp=caaspp, acgr=acgr, cgr=cgr)
    assert h.confidence == "high"
    assert "Springfield" in (h.assigned_H.school_name or "")
    # Springfield High's 4yr college rate is ~53% — meaningfully lower than TP
    assert h.quality_H.four_year_college_rate is not None
    assert h.quality_H.four_year_college_rate < 70


def test_house_score_to_flat_dict_has_expected_keys():
    """to_flat_dict produces all sheet-column keys callers depend on."""
    from src.scoring.schools.house import HouseSchoolScore
    from src.scoring.schools.boundary import AssignedSchool

    h = HouseSchoolScore(
        assigned_E=AssignedSchool("elementary", "X", "1", "9", "D", "high"),
        assigned_M=AssignedSchool("middle", "Y", "2", "9", "D", "high"),
        assigned_H=AssignedSchool("high", "Z", "3", "9", "D", "high"),
        quality_E=None, quality_M=None, quality_H=None,
        floor_composite=70.0, envelope_composite=70.0, ceiling_composite=None,
        trend_composite=None, confidence="high",
    )
    d = h.to_flat_dict()
    for key in (
        "school_assigned_E", "school_assigned_M", "school_assigned_H",
        "school_score_E", "school_score_M", "school_score_H",
        "school_floor", "school_envelope", "school_confidence",
    ):
        assert key in d, f"missing flat-dict key: {key}"
