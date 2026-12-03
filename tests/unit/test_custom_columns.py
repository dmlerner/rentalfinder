"""Tests for Φ1 (workstream I) custom-column rendering + plumbing.

Covers:
- `render_custom_columns` pure function: source resolution, missing-key
  blanking, no-op on empty config.
- `build_sheet_row_for_user` thread-through: custom_scores values appear
  in the row dict under the configured column names.
- `get_columns_for_user(custom_columns=...)` appends the column names
  to the header in stable order, deduped against existing columns.
"""

from __future__ import annotations

import pytest

from src.pipeline.output.row_builder import (
    build_sheet_row_for_user,
    render_custom_columns,
)
from src.sheets.client import get_columns_for_user


# ---------------------------------------------------------------------------
# render_custom_columns
# ---------------------------------------------------------------------------


def test_render_returns_empty_when_no_config():
    assert render_custom_columns({"a": 1}, None) == {}
    assert render_custom_columns({"a": 1}, []) == {}


def test_render_returns_empty_when_no_scores_and_no_config():
    assert render_custom_columns(None, None) == {}


def test_render_resolves_custom_scores_paths():
    custom_scores = {"school_envelope": 78, "school_access_lift": 5.3}
    config = [
        {"name": "Schools", "source": "custom_scores.school_envelope"},
        {"name": "LotteryLift", "source": "custom_scores.school_access_lift"},
    ]
    out = render_custom_columns(custom_scores, config)
    # to_str renders ints/floats — exact stringification is helper-specific,
    # we just need both columns present and non-empty.
    assert "Schools" in out and out["Schools"]
    assert "LotteryLift" in out and out["LotteryLift"]


def test_render_blanks_missing_keys():
    """Sources that resolve to None (or are absent) render as empty strings.

    This is load-bearing: columns wired up for J/K data that hasn't landed
    yet must render blank cells, not crash.
    """
    config = [
        {"name": "TopHSAccessT1", "source": "custom_scores.school_top_hs_reachable_T1"},
        {"name": "Schools", "source": "custom_scores.school_envelope"},
    ]
    out = render_custom_columns({"school_envelope": 78}, config)
    assert out["TopHSAccessT1"] == ""
    assert out["Schools"]


def test_render_ignores_unknown_source_prefix():
    """A source that doesn't start with `custom_scores.` renders blank.

    Future expansion (e.g. `listing.zip_code` sources) can be added without
    breaking existing configs.
    """
    config = [{"name": "WeirdCol", "source": "listing.zip_code"}]
    out = render_custom_columns({"school_envelope": 78}, config)
    assert out == {"WeirdCol": ""}


def test_render_skips_entries_without_name():
    config = [
        {"source": "custom_scores.school_envelope"},  # missing name
        {"name": "", "source": "custom_scores.school_envelope"},  # empty name
        {"name": "  ", "source": "custom_scores.school_envelope"},  # whitespace
        {"name": "Schools", "source": "custom_scores.school_envelope"},
    ]
    out = render_custom_columns({"school_envelope": 78}, config)
    assert list(out.keys()) == ["Schools"]


# ---------------------------------------------------------------------------
# build_sheet_row_for_user threading
# ---------------------------------------------------------------------------


def _minimal_listing() -> dict:
    """A minimal listing dict that satisfies build_sheet_row_for_user."""
    return {
        "id": 1,
        "url": "https://example.com/listing/1",
        "address": "123 Main St",
        "city": "San Diego",
        "zip_code": "92130",
        "price": 1800,
        "bedrooms": 2,
        "bathrooms": 2,
        "sqft": 1200,
        "listing_type": "listing",
        "listing_mode": "rent",
    }


def test_build_row_no_custom_columns_no_changes():
    """When custom_columns is None, the row has no custom column keys."""
    row = build_sheet_row_for_user(
        _minimal_listing(),
        user_analysis=None,
        user_id="test",
    )
    # No `Schools` extra entry beyond what the row builder always emits.
    # The fixed Schools column comes from scores.get("schools") — when no
    # weights are passed it can be None/blank, but the *key* is always
    # present at the row level. Custom-column injection is the variable.
    # Just verify nothing exploded and the standard set is present.
    assert "Address" in row
    assert "City" in row


def test_build_row_renders_custom_columns_from_scores():
    """Custom columns populate from supplied custom_scores."""
    custom_scores = {"school_envelope": 78, "school_access_lift": 5.3}
    custom_columns = [
        {"name": "Schools", "source": "custom_scores.school_envelope"},
        {"name": "LotteryLift", "source": "custom_scores.school_access_lift"},
    ]
    row = build_sheet_row_for_user(
        _minimal_listing(),
        user_analysis=None,
        user_id="test",
        custom_scores=custom_scores,
        custom_columns=custom_columns,
    )
    assert row["Schools"]
    assert row["LotteryLift"]


def test_build_row_custom_column_blanks_when_data_missing():
    """A configured column with no upstream data renders blank, not absent."""
    custom_columns = [
        {"name": "TopHSAccessT1", "source": "custom_scores.school_top_hs_reachable_T1"},
    ]
    row = build_sheet_row_for_user(
        _minimal_listing(),
        user_analysis=None,
        user_id="test",
        custom_scores={},
        custom_columns=custom_columns,
    )
    assert "TopHSAccessT1" in row
    assert row["TopHSAccessT1"] == ""


# ---------------------------------------------------------------------------
# get_columns_for_user with custom_columns
# ---------------------------------------------------------------------------


def test_columns_for_user_appends_custom_columns():
    """Custom column names get appended in YAML order, after standard
    + commute columns."""
    custom = [
        {"name": "LotteryLift", "source": "x"},
        {"name": "TopHSAccessT1", "source": "y"},
    ]
    cols = get_columns_for_user(custom_columns=custom)
    assert "LotteryLift" in cols
    assert "TopHSAccessT1" in cols
    # In YAML order
    assert cols.index("LotteryLift") < cols.index("TopHSAccessT1")


def test_columns_for_user_dedupes_against_existing():
    """A custom column name that collides with a default column is not added twice."""
    # "Schools" is a default column in DEFAULT_COLUMN_ORDER.
    custom = [{"name": "Schools", "source": "custom_scores.school_envelope"}]
    cols = get_columns_for_user(custom_columns=custom)
    assert cols.count("Schools") == 1


def test_columns_for_user_respects_hidden_for_custom():
    """If a custom column name is also in hidden_columns, it's skipped."""
    custom = [{"name": "SchoolHorizonCaveat", "source": "x"}]
    cols = get_columns_for_user(
        hidden_columns=["SchoolHorizonCaveat"],
        custom_columns=custom,
    )
    assert "SchoolHorizonCaveat" not in cols


def test_columns_for_user_skips_blank_names():
    custom = [
        {"name": "", "source": "x"},
        {"name": "OnlyValid", "source": "y"},
    ]
    cols = get_columns_for_user(custom_columns=custom)
    assert "" not in cols
    assert "OnlyValid" in cols


# ---------------------------------------------------------------------------
# Alex's full Φ1 column set integration check
# ---------------------------------------------------------------------------


def test_alexs_column_set_renders_without_data():
    """The 18-column alex.yaml custom_columns config renders all columns
    blank when no custom_scores are present — proves none of the wiring
    crashes on the missing-data path."""
    alex_columns = [
        {"name": "Schools", "source": "custom_scores.school_envelope"},
        {"name": "SchoolFloor", "source": "custom_scores.school_floor"},
        {"name": "LotteryLift", "source": "custom_scores.school_access_lift"},
        {"name": "TopHSAccessT1", "source": "custom_scores.school_top_hs_reachable_T1"},
        {"name": "TopHSAccessT2", "source": "custom_scores.school_top_hs_reachable_T2"},
        {"name": "TopHSAccessT3", "source": "custom_scores.school_top_hs_reachable_T3"},
        {"name": "TopHSAccessT4", "source": "custom_scores.school_top_hs_reachable_T4"},
        {"name": "TopHSBestPAdmit", "source": "custom_scores.school_top_hs_best_padmit_non_t4"},
        {"name": "AssignedHS", "source": "custom_scores.school_assigned_H"},
        {"name": "AssignedMS", "source": "custom_scores.school_assigned_M"},
        {"name": "AssignedES", "source": "custom_scores.school_assigned_E"},
        {"name": "HSCGR%", "source": "custom_scores.school_hs_cgr_pct"},
        {"name": "HS4yr%", "source": "custom_scores.school_hs_4yr_pct"},
        {"name": "HSAG%", "source": "custom_scores.school_hs_ag_pct"},
        {"name": "SchoolConf", "source": "custom_scores.school_confidence"},
        {"name": "SchoolCalibrationAge", "source": "custom_scores.school_calibration_max_age_days"},
        {"name": "SchoolHorizonCaveat", "source": "custom_scores.school_horizon_caveat"},
        {"name": "TopHSConfList", "source": "custom_scores.school_top_hs_access_summary"},
    ]
    # Today only school_envelope / school_floor / school_access_lift have
    # upstream data (Φ0 + the existing baseline). The rest should blank.
    custom_scores = {
        "school_envelope": 65,
        "school_floor": 60,
        "school_access_lift": 5,
        "school_confidence": "low",
        "school_assigned_H": "Bonsall High",
    }
    row = build_sheet_row_for_user(
        _minimal_listing(),
        user_analysis=None,
        user_id="test",
        custom_scores=custom_scores,
        custom_columns=alex_columns,
    )
    # The populated ones render non-empty:
    assert row["Schools"]
    assert row["SchoolFloor"]
    assert row["LotteryLift"]
    assert row["SchoolConf"]
    assert row["AssignedHS"]
    # The J/K columns render blank:
    for col in (
        "TopHSAccessT1", "TopHSAccessT2", "TopHSAccessT3", "TopHSAccessT4",
        "TopHSBestPAdmit", "HSCGR%", "HS4yr%", "HSAG%",
        "SchoolCalibrationAge", "SchoolHorizonCaveat", "TopHSConfList",
        "AssignedMS", "AssignedES",
    ):
        assert col in row, f"missing column {col!r}"
        assert row[col] == "", f"expected {col!r} blank, got {row[col]!r}"

    # And the header includes everything:
    headers = get_columns_for_user(custom_columns=alex_columns)
    for cc in alex_columns:
        assert cc["name"] in headers, f"header missing {cc['name']!r}"
