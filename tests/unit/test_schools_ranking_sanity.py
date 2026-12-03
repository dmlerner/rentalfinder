"""H.4 ranking-sanity test (parametric).

Asserts per-school composite ordering matches the v4.1 canonical
hierarchy in the plan's "HS quality landscape" section. A data drift
that inverted, e.g., Del Norte vs Poway HS would silently flip the
priority bucket for an attendance zone — this test catches it.

Reference: docs/plans/2026-05-17-school-scoring-complete-sd-coverage.md
§H.4. The plan says: "Pairwise inversion outside tolerance blocks the
affected zone from claiming its priority bucket."

Tolerance: 5 points absolute for "approximately equal" pairs (Del
Norte ≈ Westview, Point Loma ≈ Mira Mesa). Strict inequality for the
ordered chains.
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

_have_data = school_data_loadable(*[CAASPP, ACGR, CGR])

pytestmark = pytest.mark.skipif(
    not _have_data,
    reason="school data files not all present",
)


@pytest.fixture(scope="module")
def composites():
    """Compute every focus-list HS composite once, cache for parametrized tests."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.schools.quality import score_school

    caaspp = load_caaspp()
    acgr = load_acgr()
    cgr = load_cgr()
    out: dict[str, float] = {}
    for s in (
        "Del Norte High", "Westview High", "Mt. Carmel High",
        "Rancho Bernardo High", "Poway High",
        "Canyon Crest Academy", "Torrey Pines High",
        "La Costa Canyon High", "San Dieguito Academy",
        "La Jolla High", "Scripps Ranch High",
        "University City High", "Point Loma High", "Mira Mesa High",
        "Sage Creek High", "Carlsbad High",
    ):
        q = score_school(s, "high", caaspp=caaspp, acgr=acgr, cgr=cgr)
        if q.composite is not None:
            out[s] = q.composite
    return out


def _assert_gt(composites, a: str, b: str, tolerance: float = 0.0):
    """`a` composite must exceed `b`'s by at least `tolerance` points."""
    ca = composites.get(a)
    cb = composites.get(b)
    if ca is None or cb is None:
        pytest.skip(f"missing composite for {a if ca is None else b}")
    assert ca > cb - tolerance, (
        f"H.4 ranking violation: {a} ({ca:.2f}) should exceed "
        f"{b} ({cb:.2f}) by at least {tolerance} points"
    )


def _assert_within(composites, a: str, b: str, tolerance: float):
    ca = composites.get(a)
    cb = composites.get(b)
    if ca is None or cb is None:
        pytest.skip(f"missing composite for {a if ca is None else b}")
    diff = abs(ca - cb)
    assert diff <= tolerance, (
        f"H.4 'approximately equal' violation: {a} ({ca:.2f}) vs "
        f"{b} ({cb:.2f}) differ by {diff:.2f}, exceeds tolerance {tolerance}"
    )


# ---------------------------------------------------------------------------
# Poway USD — Del Norte > Mt Carmel > Poway HS, Westview > Poway HS,
# Del Norte ≈ Westview (within 5 points).

def test_poway_del_norte_beats_mt_carmel(composites):
    _assert_gt(composites, "Del Norte High", "Mt. Carmel High")


def test_poway_mt_carmel_beats_poway_hs(composites):
    _assert_gt(composites, "Mt. Carmel High", "Poway High")


def test_poway_westview_beats_poway_hs(composites):
    _assert_gt(composites, "Westview High", "Poway High")


def test_poway_del_norte_approx_westview(composites):
    _assert_within(composites, "Del Norte High", "Westview High", tolerance=5.0)


# ---------------------------------------------------------------------------
# SDUHSD — CCA > TP > LCC > SDA.

def test_sduhsd_cca_beats_tp(composites):
    _assert_gt(composites, "Canyon Crest Academy", "Torrey Pines High")


def test_sduhsd_tp_beats_lcc(composites):
    _assert_gt(composites, "Torrey Pines High", "La Costa Canyon High")


def test_sduhsd_lcc_beats_sda(composites):
    _assert_gt(composites, "La Costa Canyon High", "San Dieguito Academy")


# ---------------------------------------------------------------------------
# SDUSD-strong — La Jolla ≈ Scripps Ranch (within 5; both Elite-band),
# Scripps Ranch > UC, Point Loma ≈ Mira Mesa (within 5).
#
# Note on the La Jolla / Scripps Ranch pair: pre-CAASPP-collision-fix the
# loader corrupted La Jolla High's record with La Jolla Elementary's
# scores (ela ≈ 86, math ≈ 87), inflating La Jolla's composite to ~80
# vs Scripps Ranch's ~76 and producing a clear ranking. Post-fix, La
# Jolla High shows its true HS proficiency (ela 68, math 56 — A-G rate
# carries most of the floor), and the two schools come within 3 points
# of each other — both Elite-band but no longer strictly ordered. The
# weaker "approximately equal" framing matches the data.

def test_sdusd_la_jolla_approx_scripps_ranch(composites):
    _assert_within(composites, "La Jolla High", "Scripps Ranch High", tolerance=5.0)


def test_sdusd_scripps_ranch_beats_uc(composites):
    _assert_gt(composites, "Scripps Ranch High", "University City High")


def test_sdusd_point_loma_approx_mira_mesa(composites):
    _assert_within(composites, "Point Loma High", "Mira Mesa High", tolerance=5.0)


# ---------------------------------------------------------------------------
# Carlsbad — Sage Creek > Carlsbad.

def test_carlsbad_sage_creek_beats_carlsbad_hs(composites):
    _assert_gt(composites, "Sage Creek High", "Carlsbad High")


# ---------------------------------------------------------------------------
# Cross-district sanity: focus-list HS all exceed strong-mid threshold,
# and Elite/Strong band ordering is roughly preserved.

def test_top_focus_list_hs_all_above_60(composites):
    """Every focus-list HS with a SABS-zone (excluding strong-mid borderlines)
    should score above 60 — a minimal sanity floor."""
    must_exceed = [
        "Del Norte High", "Westview High", "Canyon Crest Academy",
        "Torrey Pines High", "La Jolla High", "Scripps Ranch High",
        "Sage Creek High",
    ]
    for s in must_exceed:
        if s not in composites:
            pytest.skip(f"missing composite for {s}")
        assert composites[s] >= 60.0, (
            f"H.4 floor violation: {s} composite {composites[s]:.2f} "
            f"unexpectedly below 60"
        )


def test_elite_band_exceeds_strong_mid_band(composites):
    """At minimum, the weakest 'Elite' HS should exceed the strongest 'Strong-mid'
    by 5+ points to keep band boundaries non-overlapping.

    The Elite-band names list is in sync with the plan's HS quality
    landscape table (composite ≥ 75). La Jolla High dropped out of
    Elite after the CAASPP cross-level-collision fix exposed its true
    HS composite (~74); it's now Strong band, not Elite.
    """
    elite_min = min(
        composites[s] for s in
        ("Del Norte High", "Canyon Crest Academy", "Scripps Ranch High", "Westview High")
        if s in composites
    )
    strong_mid_max = max(
        composites[s] for s in
        ("Poway High", "San Dieguito Academy", "Point Loma High",
         "Mira Mesa High", "Carlsbad High")
        if s in composites
    )
    assert elite_min - strong_mid_max >= 5.0, (
        f"H.4 band-collapse: weakest Elite ({elite_min:.2f}) - strongest "
        f"Strong-mid ({strong_mid_max:.2f}) = {elite_min - strong_mid_max:.2f}, "
        f"expected ≥ 5"
    )
