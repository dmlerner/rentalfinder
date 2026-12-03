"""House-level confidence rollup tests across all per-level states.

The rollup combines per-level AssignedSchool.confidence values into
the house-level HouseSchoolScore.confidence. Priority (highest-
attention first):

    "ambiguous" — §J.1 overlay-conflict couldn't resolve cleanly
    "low"       — Φ14 inferred-school path, or "uncovered"
    "high"      — every level resolved cleanly

These tests use synthetic AssignedSchool inputs to exercise every
combination without depending on real boundary data.
"""

from __future__ import annotations

import pytest

from src.scoring.schools.boundary import AssignedSchool
from src.scoring.schools.house import rollup_confidence


# Test matrix: every meaningful combination.
@pytest.mark.parametrize("confs,expected", [
    # All high → high.
    (("high", "high", "high"), "high"),
    # Any uncovered → low.
    (("uncovered", "high", "high"), "low"),
    (("high", "uncovered", "high"), "low"),
    (("high", "high", "uncovered"), "low"),
    (("uncovered", "uncovered", "uncovered"), "low"),
    # Any inferred-low → low.
    (("low", "high", "high"), "low"),
    (("high", "low", "high"), "low"),
    # Mix uncovered + low → low.
    (("low", "uncovered", "high"), "low"),
    # Any ambiguous → ambiguous (takes priority over low/uncovered).
    (("ambiguous", "high", "high"), "ambiguous"),
    (("high", "ambiguous", "high"), "ambiguous"),
    (("high", "high", "ambiguous"), "ambiguous"),
    (("ambiguous", "low", "high"), "ambiguous"),
    (("ambiguous", "uncovered", "high"), "ambiguous"),
    (("ambiguous", "uncovered", "low"), "ambiguous"),
])
def test_house_confidence_rollup(confs, expected):
    """Exercises the shared `rollup_confidence` directly — same function
    score_house uses, so the parameterized cases gate the production
    code path rather than a duplicated inline copy."""
    assert rollup_confidence(confs) == expected, (
        f"per-level {confs} should roll up to '{expected}', got '{rollup_confidence(confs)}'"
    )


def test_score_house_propagates_ambiguous_when_boundary_returns_it(monkeypatch):
    """End-to-end: when assign_schools returns an ambiguous level (which
    it can do post-§J.1 wiring), score_house surfaces 'ambiguous' at the
    house level."""
    from src.scoring.schools import house as house_mod

    # Stub assign_schools to return an ambiguous HS level.
    def fake_assign(lat, lon, **kwargs):
        return {
            "elementary": AssignedSchool("elementary", "Sage Canyon", "n", "l", "Del Mar Union Elementary", "high"),
            "middle": AssignedSchool("middle", "Carmel Valley Middle", "n", "l", "San Dieguito Union High", "high"),
            "high": AssignedSchool("high", None, None, None, None, "ambiguous"),
        }

    monkeypatch.setattr(house_mod, "assign_schools", fake_assign)
    # Stub pubschls to None so the inference path stays quiet.
    monkeypatch.setattr(house_mod, "load_pubschls", lambda: None)

    h = house_mod.score_house(
        32.9281, -117.19765,
        caaspp=None, acgr=None, cgr=None, caaspp_trend=None,
    )
    assert h.confidence == "ambiguous"
    assert h.assigned_H.school_name is None


def test_score_house_ambiguous_preserves_district_for_t2_enumeration(monkeypatch):
    """Regression gate for the ambiguous-district preservation fix
    (commit 1d15e02a529f). When assign_schools returns confidence=
    'ambiguous' AT a level but the district was preserved from the
    multi-hit polygons, score_house's enumerate_access_set call must
    still receive that district so T2 in-district options are
    enumerated.

    Pre-fix: ambiguous → district_name=None, the T2 enumeration was
    silently skipped because `enumerate_access_set(assigned_district=
    None, ...)` returned only T4 options. Result: the lottery layer
    silently dropped the entire district's choice options for the
    ambiguous level — for the user, an audit-flagged 'ambiguous'
    assignment looked identical to 'unrecoverably-uncovered'.

    Post-fix: ambiguous + preserved district → T2 enumeration runs.
    This test stubs assign_schools to return that exact shape at the
    ES level and asserts the per-level composite is non-None (T2
    options found at least one current-roster school with a
    composite, so envelope_score returned a real number rather than
    None for the level)."""
    from pathlib import Path
    from src.scoring.schools import house as house_mod
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.acgr_loader import load_acgr

    if not Path(".school_data_cache/pubschls.txt").exists():
        pytest.skip("pubschls.txt not present — can't exercise T2 enumeration")

    # Stub assign_schools: ambiguous ES with district preserved
    # (the exact post-fix shape from test_ambiguous_assignment_preserves_district)
    def fake_assign(lat, lon, **kwargs):
        return {
            "elementary": AssignedSchool(
                "elementary", None, None, None,
                "Valley Center-Pauma Unified",  # preserved district
                "ambiguous",
            ),
            "middle": AssignedSchool(
                "middle", "Valley Center Middle", "n", "l",
                "Valley Center-Pauma Unified", "high",
            ),
            "high": AssignedSchool(
                "high", "Valley Center High", "n", "l",
                "Valley Center-Pauma Unified", "high",
            ),
        }

    monkeypatch.setattr(house_mod, "assign_schools", fake_assign)

    h = house_mod.score_house(
        39.2628, -104.8233,
        caaspp=load_caaspp(),
        acgr=load_acgr(),
        cgr=load_cgr(),
        caaspp_trend=None,
    )

    # Ambiguous level: school_name stays None, confidence ambiguous,
    # district preserved.
    assert h.assigned_E.school_name is None
    assert h.assigned_E.confidence == "ambiguous"
    assert h.assigned_E.district_name == "Valley Center-Pauma Unified"

    # Roll-up: ambiguous beats high → house-level confidence
    # is 'ambiguous'.
    assert h.confidence == "ambiguous"

    # The critical assertion: envelope_composite is non-None at the
    # house level. If T2 enumeration was silently dropped (the
    # pre-fix bug), the ambiguous ES level's per-level composite
    # would be None and pull the years-weighted envelope down to
    # only the MS+HS contribution. Post-fix, T2 in-district options
    # for Valley Center-Pauma Unified are enumerated, the access
    # set's expected-value lift contributes to the ES envelope,
    # and the house-level envelope is computable.
    assert h.envelope_composite is not None, (
        "envelope_composite is None — T2 enumeration likely failed "
        "for the ambiguous ES level. Check that score_house passes "
        "the preserved district_name to enumerate_access_set."
    )
