"""Workstream A (Φ0) regression tests: lottery bug + T1-fallback district inference.

Validates the three behaviors the v4.1 plan promises for SABS-uncovered
addresses:

1. **Lottery bug fix** — uncovered addresses with reachable T4 charters
   now produce a positive `envelope_composite`, where the pre-Φ0 code
   silently dropped T4 charter credit (the `if q is None: continue`
   guard at house.py:231 skipped the entire access-set enumeration).

2. **"No T1, no T4" None semantics** — uncovered addresses with no
   reachable T4 AND no inferable T2 get `per_level_composite[level] =
   None`, not `0.0`. This prevents the averaging-bug regression where
   `_years_weighted` would drag the composite down by treating 0.0 as
   a real signal at that level.

3. **T1-fallback district inference** — when SABS leaves a level
   uncovered, `infer_district` resolves the address to its district
   via nearest pubschls school at level. Verified for Bonsall, Oakdale,
   Lakewood, National Elementary, plus desert/ocean ambiguity-returns-
   None cases.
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


# Bonsall HS-level addresses (SABS uncovered, T4 charters reachable).
# Bonsall HS sits at (39.296, -105.176); these are points in/near the
# Bonsall Unified service area.
_BONSALL_HS = [
    (39.296, -105.176),
    (39.286, -105.215),
    (39.305, -105.150),
    (39.298, -105.184),
    (39.310, -105.180),
]

# Oakdale City Unified HS-level addresses.
_OAKDALE_HS = [
    (39.038, -104.866),
    (39.040, -104.890),
    (39.025, -104.870),
    (39.045, -104.875),
    (39.030, -104.880),
]

# Lakewood Union Elementary ES-level addresses (SABS uncovered at ES;
# HS is Grossmont UHSD and covered separately).
_LAKEWOOD_ES = [
    (39.834, -104.770),
    (39.821, -104.795),
    (39.831, -104.760),
]

# National Elementary ES-level addresses (SABS uncovered at ES;
# MS/HS is Sweetwater UHSD and covered separately).
_NATIONAL_ES = [
    (32.676, -117.097),
    (32.680, -117.080),
    (32.670, -117.090),
]

# Truly uncovered points with neither T1 nor T4 nor inferable T2.
# These exercise the "no T1, no T4 → None" rule. Pacific Ocean +
# far-east-of-county empty desert.
_NO_SIGNAL_HS = [
    (32.50, -118.00),
    (32.40, -118.20),
    (32.30, -118.50),
    (32.20, -118.80),
    (32.10, -119.00),
    (39.85, -104.10),
    (39.30, -104.00),
    (39.40, -104.00),
    (39.95, -104.00),
]


# ---------------------------------------------------------------------------
# Test fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def caaspp():
    from src.scoring.caaspp_loader import load_caaspp
    return load_caaspp()


@pytest.fixture(scope="module")
def acgr():
    from src.scoring.acgr_loader import load_acgr
    return load_acgr()


@pytest.fixture(scope="module")
def cgr():
    from src.scoring.schools.cgr_loader import load_cgr
    return load_cgr()


@pytest.fixture(scope="module")
def pubschls():
    from src.scoring.schools.pubschls_loader import load_pubschls
    return load_pubschls()


# ---------------------------------------------------------------------------
# (1) Lottery bug fix: uncovered + T4 → positive envelope
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("lat,lon", _BONSALL_HS + _OAKDALE_HS)
def test_uncovered_hs_with_t4_yields_positive_envelope(
    lat, lon, caaspp, acgr, cgr,
):
    """Pre-Φ0 these addresses silently produced no HS envelope contribution.

    After Φ0, T4 charters within commute range lift the envelope to a
    positive value. After Φ14 the per-level confidence also flips from
    'uncovered' to 'low' because the nearest-school inference now
    supplies the floor signal that was missing. Both layers are still
    visible in the envelope: floor from inferred school, lift from T4.
    """
    from src.scoring.schools.house import score_house

    h = score_house(lat, lon, caaspp=caaspp, acgr=acgr, cgr=cgr)
    # Φ14: per-level confidence is now 'low' (inferred), not 'uncovered'.
    # The address is still SABS-uncovered — what changed is that we
    # surface the nearest-school floor signal rather than dropping it.
    assert h.assigned_H.confidence == "low"
    # Per-level HS composite carries the floor from the inferred school
    # plus access-set lift from T4 charters (and any inferred-district
    # T2). Pre-Φ14 the floor was missing; pre-Φ0 the lift was missing.
    assert h.envelope_composite is not None, \
        f"envelope unexpectedly None at ({lat}, {lon})"
    # Strictly positive (Φ14 floor + Φ0 lift both contribute > 0).
    assert h.envelope_composite > 0.0


# ---------------------------------------------------------------------------
# (2) No-T1-no-T4 → per-level composite is None (averaging-bug prevention)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("lat,lon", _NO_SIGNAL_HS)
def test_uncovered_hs_without_t4_yields_none_envelope(
    lat, lon, caaspp, acgr, cgr,
):
    """Pacific Ocean + east-county-desert points have no signal at any level.

    Pre-Φ0: legacy fallback would yield None or fall through to closest-
    school heuristic. Post-Φ0: envelope_composite is None across the
    board — verifying that we don't synthesize a 0.0 score that would
    poison the years-weighted average.
    """
    from src.scoring.schools.house import score_house

    h = score_house(lat, lon, caaspp=caaspp, acgr=acgr, cgr=cgr)
    # All three levels should be uncovered with no inferable district
    # and no T4 in range → envelope and floor both None.
    assert h.assigned_E.confidence == "uncovered"
    assert h.assigned_M.confidence == "uncovered"
    assert h.assigned_H.confidence == "uncovered"
    assert h.envelope_composite is None, \
        f"expected envelope=None at ({lat}, {lon}), got {h.envelope_composite}"
    assert h.floor_composite is None


# ---------------------------------------------------------------------------
# (3) T1-fallback district inference correctness (≥20 addresses)
# ---------------------------------------------------------------------------


# 5 + 5 + 3 + 3 = 16 known-district, + 4 ambiguous-returns-None = 20.
_INFERENCE_CASES = (
    [(lat, lon, "high",       "Bonsall Unified")           for lat, lon in _BONSALL_HS]
    + [(lat, lon, "high",       "Oakdale City Unified")       for lat, lon in _OAKDALE_HS]
    + [(lat, lon, "elementary", "Lakewood Union Elementary")   for lat, lon in _LAKEWOOD_ES]
    + [(lat, lon, "elementary", "National Elementary")       for lat, lon in _NATIONAL_ES]
    + [(lat, lon, "high",       None)                        for lat, lon in _NO_SIGNAL_HS[:4]]
)
assert len(_INFERENCE_CASES) >= 20, "spec requires ≥20 inference test points"


@pytest.mark.parametrize("lat,lon,level,expected_district", _INFERENCE_CASES)
def test_infer_district_resolves_uncovered_addresses(
    lat, lon, level, expected_district, pubschls,
):
    """`infer_district` returns the right district for SABS-uncovered points.

    Covers the canonical uncovered districts (Bonsall, Oakdale, Lakewood,
    National) plus ambiguous-no-school-nearby points (None expected).
    """
    from src.scoring.schools.district_inference import infer_district

    got = infer_district(lat, lon, level, pubschls)
    assert got == expected_district, \
        f"at ({lat}, {lon}) level={level}: expected {expected_district!r}, got {got!r}"


def test_infer_district_returns_none_for_ocean(pubschls):
    """Points beyond the max-distance cap return None unambiguously."""
    from src.scoring.schools.district_inference import infer_district

    assert infer_district(32.5, -118.5, "high", pubschls) is None
    assert infer_district(32.5, -118.5, "middle", pubschls) is None
    assert infer_district(32.5, -118.5, "elementary", pubschls) is None


def test_infer_district_ambiguity_ratio_kicks_in(pubschls):
    """When two districts' nearest schools at level are within the ambiguity
    ratio, return None rather than guessing."""
    from src.scoring.schools.district_inference import infer_district

    # ambiguity_ratio defaults to 1.2. Force ambiguity with a very wide
    # ratio: any address with a sibling-district middle within 10x of
    # the nearest hits the ambiguity guard. Picking a far-east desert
    # address (somewhere with no obviously-zoned district) so the
    # nearest middles are scattered across multiple districts at
    # similar distances. Pre-v5 cache, Oakdale town was the sentinel
    # for this — but the v5 EILName-tiebreaker correctly classifies
    # Olive Peirce Middle (gs=6-12, name says "Middle") as a middle
    # school in Oakdale Unified, which now clearly dominates Oakdale-area
    # middle queries. Use a more remote address instead.
    got = infer_district(
        39.95, -104.45, "middle", pubschls,  # far-east SD county
        ambiguity_ratio=10.0,
    )
    assert got is None


# ---------------------------------------------------------------------------
# Extra regression: existing covered addresses unchanged
# ---------------------------------------------------------------------------


def test_carmel_valley_envelope_unchanged_by_fix(caaspp, acgr, cgr):
    """Φ0 fix must not regress fully-covered addresses.

    Carmel Valley (full SABS coverage at every level) should still produce
    confidence='high' and a Torrey-Pines-anchored composite.
    """
    from src.scoring.schools.house import score_house

    h = score_house(lat=32.9281, lon=-117.19765,
                    caaspp=caaspp, acgr=acgr, cgr=cgr)
    assert h.confidence == "high"
    assert h.envelope_composite is not None
    assert h.envelope_composite >= 70  # Torrey Pines anchor
    assert h.floor_composite is not None


def test_uncovered_address_overall_confidence_stays_low(caaspp, acgr, cgr):
    """Per Φ14 spec: SABS-uncovered levels are now 'low'-confidence
    (inferred), not 'uncovered'. The overall house.confidence still
    rolls up to 'low' because at least one level is inferred.
    """
    from src.scoring.schools.house import score_house

    h = score_house(lat=39.296, lon=-105.176,  # Bonsall HS area
                    caaspp=caaspp, acgr=acgr, cgr=cgr)
    assert h.confidence == "low"
    # Φ14: per-level confidence flips to 'low' (inferred). The address
    # is still SABS-uncovered; the new signal is the nearest-school
    # inference filling in the floor for an otherwise-blank level.
    assert h.assigned_H.confidence == "low"
    # And we now surface the inferred school name.
    assert h.assigned_H.school_name is not None
    assert h.assigned_H.school_name == "Bonsall High"


# ---------------------------------------------------------------------------
# Envelope contract: envelope_composite ≥ floor_composite
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("lat,lon,label", [
    (32.9281, -117.19765, "Carmel Valley (Torrey Pines T1)"),
    (32.9166, -117.1432,  "Mira Mesa SDUSD"),
    (33.143, -117.166,    "San Marcos USD"),
    (39.296, -105.176,    "SITE-N Bonsall (uncovered, low conf)"),
    (32.7790, -117.1490,  "Linda Vista SDUSD"),
    (32.8654, -117.2231,  "UCSD area SDUSD"),
    (33.205, -117.075,    "Springfield"),
])
def test_envelope_never_below_floor(caaspp, acgr, cgr, lat, lon, label):
    """Honor `HouseSchoolScore` docstring contract:
    `envelope_composite will be ≥ floor`.

    Pre-fix counter-example was Carmel Valley: floor=82.6, env=77.4
    (–5.2 below floor) because Torrey Pines' q.composite (73.4)
    dropped below q.floor (79.5) — the ceiling+trend weights in
    quality.py pull the headline blend below the broad-attainment
    metric for top-tier schools whose top-end college-going rate
    isn't as strong as their A-G / grad-rate / CAASPP floor. The
    fix in house.score_house starts the access-set envelope from
    max(q.floor, q.composite) per level, and clamps the aggregate
    composite to ≥ floor as defense-in-depth.

    Buyers see envelope_composite as the realistic upper bound of
    "guaranteed + lottery access" — letting it dip below the
    guarantee violates that user-facing contract."""
    from src.scoring.schools.house import score_house

    h = score_house(lat=lat, lon=lon, caaspp=caaspp, acgr=acgr, cgr=cgr)
    if h.floor_composite is None or h.envelope_composite is None:
        return  # no signal at this address — vacuous
    assert h.envelope_composite >= h.floor_composite - 1e-9, (
        f"{label}: envelope={h.envelope_composite:.3f} "
        f"< floor={h.floor_composite:.3f} — violates the "
        f"`envelope ≥ floor` invariant from HouseSchoolScore docstring."
    )
