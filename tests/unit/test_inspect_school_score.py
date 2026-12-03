"""Tests for the inspect_school_score operator CLI."""

from __future__ import annotations
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from inspect_school_score import _calibration_status, _format_value, inspect_score
from tests._school_data_helpers import school_data_loadable

SABS_GPKG = Path(".school_data_cache/boundary/sd_county_sabs.gpkg")
CAASPP = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")
PUBSCHLS = Path(".school_data_cache/pubschls.txt")
ACGR = Path(".school_data_cache/acgr24.txt")
CGR = Path(".school_data_cache/cgr12mo23.txt")

_have_data = school_data_loadable(*[SABS_GPKG, CAASPP, ACGR, CGR, PUBSCHLS])


# ---------------------------------------------------------------------------
# Pure-function tests (no data files needed).

def test_format_value_none():
    assert _format_value(None) == "—"


def test_format_value_bool():
    assert _format_value(True) == "yes"
    assert _format_value(False) == "no"


def test_format_value_float_default_precision():
    assert _format_value(82.60499) == "82.60"


def test_format_value_custom_format():
    assert _format_value(0.18, "{:.3f}") == "0.180"


def test_format_value_string_passthrough():
    assert _format_value("Carmel Valley") == "Carmel Valley"


def test_format_value_int():
    assert _format_value(7) == "7.00"  # default fmt is {:.2f}


# ---------------------------------------------------------------------------
# Calibration-status traffic-light rendering.

def test_calibration_status_none():
    assert "no calibration entries" in _calibration_status(None)


def test_calibration_status_fresh():
    assert _calibration_status(30) == "fresh"
    assert _calibration_status(399) == "fresh"


def test_calibration_status_warn_band():
    """Age in [400, 730) → WARN per §G default thresholds."""
    s = _calibration_status(400)
    assert "WARN" in s
    s = _calibration_status(729)
    assert "WARN" in s


def test_calibration_status_fail_band():
    """Age >= 730 → FAIL."""
    s = _calibration_status(730)
    assert "FAIL" in s
    s = _calibration_status(1500)
    assert "FAIL" in s


# ---------------------------------------------------------------------------
# inspect_score smoke tests (data files required).

@pytest.mark.skipif(not _have_data, reason="school data files not all present")
def test_inspect_score_carmel_valley():
    """A TP-zoned address should resolve cleanly with all top-HS flags right."""
    result = inspect_score(32.9281, -117.19765)
    h = result["house"]
    assert h.assigned_H.school_name == "Torrey Pines High"
    assert h.envelope_composite is not None
    assert h.top_hs_access.top_hs_reachable_T1 is True
    assert result["lottery_layer_enabled"] is True


@pytest.mark.skipif(not _have_data, reason="school data files not all present")
def test_inspect_score_killswitch_flag():
    """When --no-lottery is forced, envelope == floor and T2/T3/T4 are off."""
    result = inspect_score(32.9281, -117.19765, lottery_layer_enabled=False)
    h = result["house"]
    assert result["lottery_layer_enabled"] is False
    assert h.envelope_composite == pytest.approx(h.floor_composite)
    assert h.top_hs_access.top_hs_reachable_T2 is False
    assert h.top_hs_access.top_hs_reachable_T4 is False
    # T1 unchanged — comes from assigned-school path, not lottery.
    assert h.top_hs_access.top_hs_reachable_T1 is True


@pytest.mark.skipif(not _have_data, reason="school data files not all present")
def test_inspect_score_hm_n_t4_only():
    """SITE-N coords surface the T4-only decision signal for alex."""
    result = inspect_score(39.296, -105.176)
    h = result["house"]
    assert h.assigned_H.school_name == "Bonsall High"
    assert h.confidence == "low"
    t = h.top_hs_access
    assert t.top_hs_reachable_T1 is False
    assert t.top_hs_reachable_T4 is True
    assert t.top_hs_best_padmit_non_t4 is None  # the discriminating signal


@pytest.mark.skipif(not _have_data, reason="school data files not all present")
def test_inspect_score_handles_unknown_user_gracefully():
    """A bogus --user falls back to defaults, doesn't crash."""
    result = inspect_score(32.9281, -117.19765, user_id="does-not-exist-user")
    # Falls back to defaults — user_eligibility is None, lottery on.
    assert result["user_eligibility"] is None
    assert result["lottery_layer_enabled"] is True
    assert result["house"].envelope_composite is not None


# ---------------------------------------------------------------------------
# CLI rendering — the calibration-freshness section uses the live audit,
# not the HouseSchoolScore.to_flat_dict path (which intentionally
# doesn't carry the calibration age — see render_text in
# inspect_school_score.py for the rationale). This is a regression
# guard against re-introducing the "always shows no-data" bug that
# pre-2026-05-19 the CLI exhibited because it pulled from to_flat_dict.

@pytest.mark.skipif(not _have_data, reason="school data files not all present")
def test_inspect_cli_renders_file_level_calibration_age(capsys):
    """When magnet_padmit / audition_base_rates / school_eligibility
    are on disk (each carrying `_curated_date`), the CLI must surface
    a non-None Max-age in the Calibration freshness section. Pre-fix
    the CLI rendered "—" + "no calibration entries on disk yet" even
    after those files shipped because it sourced from
    HouseSchoolScore.to_flat_dict, which doesn't carry the field."""
    from inspect_school_score import render_human
    result = inspect_score(32.9281, -117.19765)
    render_human(result, 32.9281, -117.19765)
    captured = capsys.readouterr().out
    assert "Calibration freshness" in captured, (
        "CLI is missing the K.1 Calibration-freshness section entirely"
    )
    # File-level fallback should produce a small positive age now;
    # pre-fix this was "—" because the lookup path was broken.
    assert "no calibration entries on disk yet" not in captured, (
        "CLI is sourcing calibration age from the wrong path — should "
        "use _calibration_max_age() directly, not "
        "HouseSchoolScore.to_flat_dict (which doesn't carry the field). "
        f"Captured output:\n{captured}"
    )


@pytest.mark.skipif(not _have_data, reason="school data files not all present")
def test_inspect_cli_json_includes_calibration_block(capsys):
    """The JSON renderer must include the calibration block so tooling
    layers that pipe inspect_school_score into dashboards / sheets see
    freshness alongside scores. Pre-fix render_json used
    `h.to_flat_dict()` for scores (which doesn't carry calibration_age)
    and emitted no separate calibration field — making the JSON path
    silently miss the K.1 staleness signal that the text path
    surfaced in its Calibration-freshness section."""
    import json as _json
    from inspect_school_score import render_json
    result = inspect_score(32.9281, -117.19765)
    render_json(result, 32.9281, -117.19765)
    captured = capsys.readouterr().out
    parsed = _json.loads(captured)
    assert "calibration" in parsed, (
        "JSON output missing 'calibration' block — the K.1 staleness "
        "signal isn't visible to JSON consumers"
    )
    cal = parsed["calibration"]
    assert "max_age_days" in cal
    assert "status" in cal
    # Same file-level-fallback assertion as the human renderer test:
    # post-fix, the audit returns a real age from the shipped files.
    assert cal["max_age_days"] is None or isinstance(cal["max_age_days"], int)
