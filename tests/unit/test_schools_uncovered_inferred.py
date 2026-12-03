"""Φ14 / workstreams B.3 + B.4 — 100% coverage via nearest-school inference.

Before Φ14, addresses in SABS-uncovered districts (Bonsall, Lakewood,
Oakdale, National School District) returned `None` per-level
composites — the envelope existed only via T4 charter lift (post-Φ0)
but the floor signal was missing.

Φ14 fills the floor signal by inferring the nearest comprehensive
non-charter school at level, labeled `confidence="low"`. The
acceptance criterion is "100% coverage achieved (no null scores
anywhere)" for SD-county addresses.
"""

from __future__ import annotations
from pathlib import Path

import pytest
from tests._school_data_helpers import school_data_loadable

SABS_GPKG = Path(".school_data_cache/boundary/sd_county_sabs.gpkg")
PUBSCHLS = Path(".school_data_cache/pubschls.txt")
CAASPP = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")
ACGR = Path(".school_data_cache/acgr24.txt")
CGR = Path(".school_data_cache/cgr12mo23.txt")

_have_data = school_data_loadable(*[SABS_GPKG, CAASPP, ACGR, CGR, PUBSCHLS])

pytestmark = pytest.mark.skipif(
    not _have_data,
    reason="school-scoring data files not all present on disk",
)


# Representative SABS-uncovered addresses across the four P4 / P2 districts.
_UNCOVERED_CASES = [
    ("SITE-N / Bonsall area", 39.296, -105.176, "Bonsall"),
    ("Oakdale HS area",      39.038, -104.866, "Oakdale"),
    ("Lakewood center",       39.835, -104.770, "Lakewood"),
    ("National City",       32.6781, -117.0993, "National"),
]


def _load_all():
    """Load every CDE signal in one go for reuse across tests."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.schools.caaspp_trend import load_caaspp_multi_year
    return (
        load_caaspp(),
        load_acgr(),
        load_cgr(),
        load_caaspp_multi_year(),
    )


@pytest.mark.parametrize("label,lat,lon,district_substr", _UNCOVERED_CASES)
def test_uncovered_address_now_scores(label, lat, lon, district_substr):
    """Every SABS-uncovered address returns a non-None envelope_composite."""
    from src.scoring.schools.house import score_house
    caaspp, acgr, cgr, trend = _load_all()
    h = score_house(lat, lon, caaspp=caaspp, acgr=acgr, cgr=cgr, caaspp_trend=trend)
    assert h.envelope_composite is not None, (
        f"{label}: envelope_composite is None — Φ14 acceptance criterion "
        f"'no null scores anywhere' violated"
    )
    # Floor must also be non-None — inferred-school path supplied it.
    assert h.floor_composite is not None
    # Confidence drops to "low" because at least one level was inferred.
    assert h.confidence == "low"


@pytest.mark.parametrize("label,lat,lon,district_substr", _UNCOVERED_CASES)
def test_uncovered_address_carries_school_names(label, lat, lon, district_substr):
    """Each level has an assigned school name from the inferred district."""
    from src.scoring.schools.house import score_house
    caaspp, acgr, cgr, trend = _load_all()
    h = score_house(lat, lon, caaspp=caaspp, acgr=acgr, cgr=cgr, caaspp_trend=trend)
    # Bonsall has its own HS, Lakewood doesn't (feeds Grossmont); the
    # important constraint is that each level produces *some* school
    # name, not that it matches a specific district.
    assert h.assigned_E.school_name, f"{label}: no inferred ES school"
    assert h.assigned_M.school_name, f"{label}: no inferred MS school"
    assert h.assigned_H.school_name, f"{label}: no inferred HS school"
    # Inferred levels carry confidence="low" rather than "uncovered".
    if h.assigned_E.confidence != "high":
        assert h.assigned_E.confidence == "low"


def test_covered_address_still_high_confidence():
    """Φ14 didn't regress the SABS-covered path — Carmel Valley still high."""
    from src.scoring.schools.house import score_house
    caaspp, acgr, cgr, trend = _load_all()
    h = score_house(32.9281, -117.19765, caaspp=caaspp, acgr=acgr, cgr=cgr, caaspp_trend=trend)
    assert h.confidence == "high"
    # All three levels should have come from the SABS polygon, not
    # inference.
    assert h.assigned_E.confidence == "high"
    assert h.assigned_M.confidence == "high"
    assert h.assigned_H.confidence == "high"


def test_bonsall_address_yields_bonsall_district():
    """SITE-N coords should resolve all three levels inside Bonsall Unified."""
    from src.scoring.schools.house import score_house
    caaspp, acgr, cgr, trend = _load_all()
    h = score_house(39.296, -105.176, caaspp=caaspp, acgr=acgr, cgr=cgr, caaspp_trend=trend)
    for assigned in (h.assigned_E, h.assigned_M, h.assigned_H):
        # Each level should reside in Bonsall Unified — Bonsall has
        # exactly 1 HS / 1 MS / 2 ES, so nearest-school inference
        # routes inside the district.
        assert assigned.district_name and "Bonsall" in assigned.district_name, (
            f"{assigned.level}: expected Bonsall Unified, got {assigned.district_name!r}"
        )


def test_lakewood_es_resolves_inside_lakewood_union():
    """Lakewood center should route ES + MS to Lakewood Union ESD schools."""
    from src.scoring.schools.house import score_house
    caaspp, acgr, cgr, trend = _load_all()
    h = score_house(39.835, -104.770, caaspp=caaspp, acgr=acgr, cgr=cgr, caaspp_trend=trend)
    # Lakewood has 3 ES + 1 MS in 80005, then feeds Grossmont UHSD for HS.
    assert "Lakewood" in (h.assigned_E.district_name or "")
    assert "Lakewood" in (h.assigned_M.district_name or "")
    # HS may or may not resolve to Grossmont depending on coords;
    # what matters is non-None.
    assert h.assigned_H.school_name is not None
