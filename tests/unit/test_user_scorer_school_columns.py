"""Tests for the user-scorer-side surfacing of school custom_scores.

The J.4 / I.4 / K.1 column-wiring pipeline depends on
`UserScorer._schools_to_details` emitting the keys alex.yaml's
custom_columns reference. This file verifies every configured
column gets a populated value (or a documented None) for a
representative covered + uncovered listing.
"""

from __future__ import annotations
from pathlib import Path

import pytest

from src.scoring.user_scorer import (
    UserScorer,
    _SCHOOL_HORIZON_CAVEAT,
    _calibration_max_age,
)
from src.user_config import UserConfig
from tests._school_data_helpers import school_data_loadable

SABS_GPKG = Path(".school_data_cache/boundary/sd_county_sabs.gpkg")
PUBSCHLS = Path(".school_data_cache/pubschls.txt")
CAASPP = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")
ACGR = Path(".school_data_cache/acgr24.txt")
CGR = Path(".school_data_cache/cgr12mo23.txt")

_have_data = school_data_loadable(*[SABS_GPKG, CAASPP, ACGR, CGR, PUBSCHLS])

pytestmark = pytest.mark.skipif(
    not _have_data,
    reason="school data files not all present",
)


def _scorer():
    """Build a UserScorer with alex's profile defaults."""
    cfg = UserConfig(
        name="Test",
        email="",
        sheet_id="abc",
        listing_mode="buy",
        scoring_weights={"schools": 0.30},
    )
    return UserScorer(cfg)


# Columns alex.yaml's custom_columns block sources from custom_scores.*.
# Every one must have a key in the output dict (the value may be None
# if the underlying signal is unavailable — that's the SchoolConf="low"
# path — but the KEY must exist so the renderer doesn't see a blank).
_ALEX_CUSTOM_SCORE_KEYS = (
    "school_envelope",
    "school_floor",
    "school_access_lift",
    "school_top_hs_reachable_T1",
    "school_top_hs_reachable_T2",
    "school_top_hs_reachable_T3",
    "school_top_hs_reachable_T4",
    "school_top_hs_best_padmit_non_t4",
    "school_assigned_H",
    "school_assigned_M",
    "school_assigned_E",
    "school_hs_cgr_pct",
    "school_hs_4yr_pct",
    "school_hs_ag_pct",
    "school_confidence",
    "school_calibration_max_age_days",
    "school_horizon_caveat",
    "school_top_hs_access_summary",
)


def test_carmel_valley_listing_emits_every_alex_column():
    """A fully-covered address surfaces every column alex.yaml expects."""
    listing = {"latitude": 32.9281, "longitude": -117.19765}
    out = _scorer()._schools_to_details(listing)
    assert out is not None
    for k in _ALEX_CUSTOM_SCORE_KEYS:
        assert k in out, f"missing key {k} in custom_scores output"


def test_carmel_valley_listing_has_non_null_envelope_and_t1():
    """TP-zoned address has T1=True, envelope populated, summary non-empty."""
    listing = {"latitude": 32.9281, "longitude": -117.19765}
    out = _scorer()._schools_to_details(listing)
    assert out["school_envelope"] is not None
    assert out["school_top_hs_reachable_T1"] is True
    assert out["school_top_hs_access_summary"]


def test_hm_n_listing_emits_every_alex_column():
    """SABS-uncovered address (SITE-N / Bonsall) still surfaces every column."""
    listing = {"latitude": 33.296, "longitude": -117.176}
    out = _scorer()._schools_to_details(listing)
    assert out is not None
    for k in _ALEX_CUSTOM_SCORE_KEYS:
        assert k in out, f"missing key {k} in uncovered-address output"


def test_horizon_caveat_constant_emitted():
    """The static caveat string is non-empty and identifiable."""
    listing = {"latitude": 32.9281, "longitude": -117.19765}
    out = _scorer()._schools_to_details(listing)
    assert out["school_horizon_caveat"]
    assert "snapshot" in out["school_horizon_caveat"].lower()
    assert out["school_horizon_caveat"] == _SCHOOL_HORIZON_CAVEAT


def test_calibration_age_call_path_doesnt_crash():
    """The calibration-age helper must return either None (no calibration
    data on disk) or a non-negative int age. The original test pinned
    the value to None because pre-2026-05-19 only per-entry-dated files
    (top_hs_padmit / charter_padmit / t2_padmit / school_eligibility)
    were audited — and the first three were blocked on Φ4/Φ5/Φ6 data
    sourcing. The 2026-05-19 file-level fallback in
    `_walk_calibration_json` added magnet_padmit / audition_base_rates
    to the audit; both ship with a top-level _curated_date so the
    audit now reports a non-None age whenever those files are on disk.

    Either return shape is correct production behavior; the test's
    intent (regression on call-path crash, not pinning the numeric
    value) survives the new fallback path."""
    out = _scorer()._schools_to_details({"latitude": 32.9281, "longitude": -117.19765})
    assert "school_calibration_max_age_days" in out
    value = out["school_calibration_max_age_days"]
    assert value is None or (isinstance(value, int) and value >= 0), (
        f"school_calibration_max_age_days should be None or a "
        f"non-negative int; got {value!r}"
    )
    helper_value = _calibration_max_age()
    assert helper_value is None or (
        isinstance(helper_value, int) and helper_value >= 0
    ), f"_calibration_max_age() returned {helper_value!r}"
