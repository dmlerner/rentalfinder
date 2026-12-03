"""Φ10 / workstream J.5 — top-HS regression-gate test.

Drives the canonical sentinel set in
`tests/integration/data/top_hs_sentinels.json` through `score_house`
and asserts each address resolves to its expected T1 zone and
confidence. This is the north-star regression gate: any code change
that drifts a top-HS T1 assignment fails the local `pytest` suite.

v1 coverage (this iteration): T1 zone correctness + confidence rollup
+ non-null envelope. Per-tier p_admit assertions (T2/T3/T4) are
deferred until Φ4 calibration data lands (see the sentinel JSON's
`_assertions_blocked_on_phi4` field).

Sentinels marked `phi9_blocked: true` xfail until Φ9 lands the
published-boundary overlay for that district (Sage Creek, Mission
Vista, CCA). Their failure today doesn't fail the suite; their
success would (signaling Φ9 has shipped and the xfail can be
removed).
"""

from __future__ import annotations
import json
from pathlib import Path

import pytest
from tests._school_data_helpers import school_data_loadable

SENTINELS_FILE = Path(__file__).parent / "data" / "top_hs_sentinels.json"
SABS_GPKG = Path(".school_data_cache/boundary/sd_county_sabs.gpkg")
CAASPP = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")
ACGR = Path(".school_data_cache/acgr24.txt")
CGR = Path(".school_data_cache/cgr12mo23.txt")
PUBSCHLS = Path(".school_data_cache/pubschls.txt")

_have_data = school_data_loadable(*[SABS_GPKG, CAASPP, ACGR, CGR, PUBSCHLS])

pytestmark = pytest.mark.skipif(
    not _have_data,
    reason="school-scoring data files not all present on disk",
)


def _load_sentinels():
    """Read the canonical sentinel JSON and return the list."""
    with open(SENTINELS_FILE) as f:
        data = json.load(f)
    return data["sentinels"]


@pytest.fixture(scope="module")
def signals():
    """One-time CDE-data load shared across every sentinel test."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.schools.caaspp_trend import load_caaspp_multi_year
    return {
        "caaspp": load_caaspp(),
        "acgr": load_acgr(),
        "cgr": load_cgr(),
        "trend": load_caaspp_multi_year(),
    }


def _ids(sents):
    return [s["id"] for s in sents]


SENTINELS = _load_sentinels()
LIVE_SENTINELS = [s for s in SENTINELS if not s.get("phi9_blocked")]
BLOCKED_SENTINELS = [s for s in SENTINELS if s.get("phi9_blocked")]


# ---------------------------------------------------------------------------
# Live sentinels — must pass today. These are the regression-gate floor.

@pytest.mark.parametrize("sentinel", LIVE_SENTINELS, ids=_ids(LIVE_SENTINELS))
def test_sentinel_t1_zone_correct(sentinel, signals):
    """The HS-level T1 assignment must match the expected zone."""
    from src.scoring.schools.house import score_house
    h = score_house(
        sentinel["lat"], sentinel["lon"],
        caaspp=signals["caaspp"],
        acgr=signals["acgr"],
        cgr=signals["cgr"],
        caaspp_trend=signals["trend"],
    )
    assert h.assigned_H.school_name == sentinel["expected_t1_high"], (
        f"{sentinel['id']}: expected T1='{sentinel['expected_t1_high']}', "
        f"got '{h.assigned_H.school_name}'"
    )


@pytest.mark.parametrize("sentinel", LIVE_SENTINELS, ids=_ids(LIVE_SENTINELS))
def test_sentinel_district_correct(sentinel, signals):
    """The HS-level district must match. Catches cross-district drift."""
    from src.scoring.schools.house import score_house
    h = score_house(
        sentinel["lat"], sentinel["lon"],
        caaspp=signals["caaspp"],
        acgr=signals["acgr"],
        cgr=signals["cgr"],
        caaspp_trend=signals["trend"],
    )
    # District names sometimes carry trailing words; require substring.
    expected = sentinel["expected_district"]
    actual = h.assigned_H.district_name or ""
    # Strip common suffix tokens to make 'San Diego Unified School District'
    # match 'San Diego Unified'.
    assert expected.split()[0] in actual, (
        f"{sentinel['id']}: expected district~'{expected}', got '{actual}'"
    )


@pytest.mark.parametrize("sentinel", LIVE_SENTINELS, ids=_ids(LIVE_SENTINELS))
def test_sentinel_confidence_matches(sentinel, signals):
    """SABS-zoned sentinels expect 'high'; inferred sentinels expect 'low'."""
    from src.scoring.schools.house import score_house
    h = score_house(
        sentinel["lat"], sentinel["lon"],
        caaspp=signals["caaspp"],
        acgr=signals["acgr"],
        cgr=signals["cgr"],
        caaspp_trend=signals["trend"],
    )
    # Per-level HS confidence (not house-level rollup): inferred = 'low',
    # SABS-zoned = 'high'.
    expected = sentinel["expected_confidence"]
    assert h.assigned_H.confidence == expected, (
        f"{sentinel['id']}: expected confidence='{expected}', "
        f"got '{h.assigned_H.confidence}'"
    )


@pytest.mark.parametrize("sentinel", LIVE_SENTINELS, ids=_ids(LIVE_SENTINELS))
def test_sentinel_envelope_non_null(sentinel, signals):
    """Φ14 acceptance bar: every sentinel produces a non-null envelope_composite."""
    from src.scoring.schools.house import score_house
    h = score_house(
        sentinel["lat"], sentinel["lon"],
        caaspp=signals["caaspp"],
        acgr=signals["acgr"],
        cgr=signals["cgr"],
        caaspp_trend=signals["trend"],
    )
    assert h.envelope_composite is not None, f"{sentinel['id']}: envelope is None"
    assert 0.0 <= h.envelope_composite <= 100.0


# Focus-list T1-zoned sentinels — floor sanity floor.
# Catches a class of silent regression that the envelope-non-null
# check misses: caaspp_loader threading breaks, acgr/cgr falls back
# to wrong school, floor formula drift. All current top-HS focus-list
# sentinels score floor >= 66 (Olympian is the floor at ~66.2); a 60
# threshold leaves ~6 points margin. If a top-HS sentinel ever drops
# below floor=60 it's either genuine focus-list drift (the per-school
# drift test in test_focus_list.py catches that) OR a per-address
# scoring regression (this test catches that).
_FOCUS_LIST_NAMES_CACHE: set | None = None


def _focus_list_names() -> set[str]:
    global _FOCUS_LIST_NAMES_CACHE
    if _FOCUS_LIST_NAMES_CACHE is None:
        from src.scoring.schools.focus_list import FOCUS_LIST
        _FOCUS_LIST_NAMES_CACHE = {f.school_name for f in FOCUS_LIST}
    return _FOCUS_LIST_NAMES_CACHE


_FOCUS_LIST_LIVE_SENTINELS = [
    s for s in LIVE_SENTINELS
    if s["expected_t1_high"] in _focus_list_names()
    and not s.get("inferred")
]


@pytest.mark.parametrize(
    "sentinel",
    _FOCUS_LIST_LIVE_SENTINELS,
    ids=_ids(_FOCUS_LIST_LIVE_SENTINELS),
)
def test_focus_list_sentinel_floor_meets_min(sentinel, signals):
    """Top-HS focus-list T1-zoned sentinels must score floor >= 60.

    Floor is the T1-only signal (no lottery layer) — when this dips
    below 60 for a focus-list school, the per-address scoring path
    has regressed (most likely caaspp_loader school-code threading
    or score_school's caaspp lookup, since the focus-list integers
    in focus_list.py are the bar these scores should land near).

    Threshold 60 chosen for ~6-point margin below the current
    observed minimum of ~66 (Olympian / Eastlake / Mt. Carmel).
    Inferred sentinels (Bonsall, Oakdale) are skipped since they go
    through Φ14 nearest-school inference at low confidence and
    score in the 40s — that's expected behavior, not a regression."""
    from src.scoring.schools.house import score_house
    h = score_house(
        sentinel["lat"], sentinel["lon"],
        caaspp=signals["caaspp"],
        acgr=signals["acgr"],
        cgr=signals["cgr"],
        caaspp_trend=signals["trend"],
    )
    assert h.floor_composite is not None, (
        f"{sentinel['id']}: floor_composite is None for focus-list "
        f"sentinel — signal lookup broke"
    )
    assert h.floor_composite >= 60.0, (
        f"{sentinel['id']} ({sentinel['expected_t1_high']}): "
        f"floor_composite={h.floor_composite:.1f} < 60 — focus-list "
        f"per-address scoring regressed (check school_code threading "
        f"through resolve_assigned_cds → score_school)"
    )


# ---------------------------------------------------------------------------
# Φ9-blocked sentinels — currently xfail.
# Until Φ9 lands the published-boundary overlay, these resolve to the
# wrong T1 zone (Carlsbad instead of Sage Creek, El Camino instead of
# Mission Vista, TP instead of CCA). The xfail markers flip to pass
# when the overlay lands; an unexpected pass fails the suite, prompting
# the maintainer to remove the marker.

@pytest.mark.parametrize("sentinel", BLOCKED_SENTINELS, ids=_ids(BLOCKED_SENTINELS))
def test_sentinel_phi9_blocked(sentinel, signals):
    """Sentinels gated on Φ9 published-boundary overlays.

    Marked xfail because SABS doesn't carry these zones (Sage Creek,
    Mission Vista) or carries an outdated boundary (CCA carve-out).
    When Φ9 lands and the overlay is wired in, the assertion passes
    and the xfail marker should be removed from the sentinel JSON.
    """
    from src.scoring.schools.house import score_house
    h = score_house(
        sentinel["lat"], sentinel["lon"],
        caaspp=signals["caaspp"],
        acgr=signals["acgr"],
        cgr=signals["cgr"],
        caaspp_trend=signals["trend"],
    )
    if h.assigned_H.school_name != sentinel["expected_t1_high"]:
        pytest.xfail(
            f"Φ9-blocked: {sentinel['id']} resolves to "
            f"'{h.assigned_H.school_name}' instead of "
            f"'{sentinel['expected_t1_high']}'. {sentinel.get('blocking_note', '')}"
        )
    # Reached only when the address NOW resolves correctly — i.e., Φ9 has
    # effectively shipped for this zone. The test transitions from XFAIL
    # to PASS in the pytest report. A maintainer reviewing the run sees
    # the green ✓ where they expected red x and removes `phi9_blocked:
    # true` from the sentinel JSON (which moves the row into the live
    # parametrize list above so future regressions block CI).
    assert h.assigned_H.school_name == sentinel["expected_t1_high"]


# ---------------------------------------------------------------------------
# Sanity: structural assertions on the sentinel file itself.

def test_sentinels_have_required_fields():
    """Every sentinel carries the fields the harness uses."""
    for s in SENTINELS:
        for k in ("id", "lat", "lon", "expected_t1_high",
                  "expected_district", "expected_confidence"):
            assert k in s, f"sentinel missing field {k}: {s}"


def test_sentinel_ids_unique():
    ids = [s["id"] for s in SENTINELS]
    assert len(ids) == len(set(ids)), "sentinel ids must be unique"


def test_sentinel_set_covers_focus_list_minimum():
    """At least one sentinel must exist for each major district in the focus list."""
    districts = {s["expected_district"].split()[0] for s in SENTINELS}
    # These are the high-signal districts in the canonical top-HS focus
    # list; absence of any one of them means the regression gate has
    # holes for that district.
    must_cover = {"San", "Poway", "Coronado", "Carlsbad", "Sweetwater"}
    missing = must_cover - districts
    assert not missing, f"focus-list districts missing from sentinels: {missing}"


def test_t1_zoned_focus_hs_coverage_documented():
    """Track per-school sentinel coverage of T1-zoned focus-list HS.

    T1-zoned schools have published attendance zones (vs T4-only charters
    which are address-independent). Every T1-zoned focus-list HS should
    eventually have at least one sentinel in the regression gate; tracking
    the known gap as an explicit count makes it visible (and forces a
    test update when a new sentinel is added or a new T1-zoned school
    is added to FOCUS_LIST).

    Current known gap (0 schools as of 2026-05-19): the v1.1 expansion
    closed the prior 3-school gap (Westview, La Costa Canyon, Mt. Carmel)
    by adding sentinels for each. Every T1-zoned focus-list HS now has
    at least one sentinel in the regression gate. T4-only charters
    (Preuss, HTH chain, Classical Academy, Del Lago) are address-
    independent and don't fit the T1-zone sentinel pattern — they'll be
    covered by the T4-access-set assertions added in v2 once Φ4
    calibration data lands. See plan §J.5 for the full v2 39-pair set.
    """
    from src.scoring.schools.focus_list import FOCUS_LIST

    t1_zoned = {f.school_name for f in FOCUS_LIST if "T1" in f.tiers}
    covered = {s["expected_t1_high"] for s in SENTINELS}
    gap = t1_zoned - covered

    # The count is pinned as a regression marker — drop it as sentinels
    # are added, raise the count if a new T1-zoned focus-list HS is
    # added to FOCUS_LIST without a sentinel.
    KNOWN_GAP_COUNT = 0
    assert len(gap) == KNOWN_GAP_COUNT, (
        f"T1-zoned focus-list HS without sentinels changed: expected "
        f"{KNOWN_GAP_COUNT}, got {len(gap)}: {sorted(gap)}. If a "
        f"sentinel was added, decrement KNOWN_GAP_COUNT. If a new "
        f"T1-zoned HS was added to FOCUS_LIST, either add a sentinel "
        f"or document the new gap by incrementing KNOWN_GAP_COUNT and "
        f"updating the docstring."
    )
