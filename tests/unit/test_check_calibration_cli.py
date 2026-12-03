"""Tests for the K.1 staleness CLI's three operator-diagnostic states.

The CLI distinguishes three operationally-distinct states the operator
needs to recognize:
  1. No calibration files on disk — emit-skeletons step pending.
  2. Files exist, 0 calibrated entries — skeletons but operator hasn't
     filled rows yet (legacy code path; rare today since the template
     generator emits real rows).
  3. Files exist with many entries but most are unparseable — post-
     template-generator, operator started filling but most rows still
     lack source_published_date.

Each state needs its own warning so the operator can distinguish
"hasn't run the emitter" from "has run the emitter but data not
sourced". This file verifies the underlying logic without depending
on actual logging side effects.
"""

from __future__ import annotations

import json
from datetime import date

from src.scoring.schools.calibration_age import (
    audit_calibration_files,
)


def test_state_1_missing_files_surfaces_via_missing_files(tmp_path):
    """No files on disk → missing_files names them all."""
    nope1 = tmp_path / "top_hs_padmit.json"
    nope2 = tmp_path / "charter_padmit.json"
    report = audit_calibration_files([nope1, nope2])
    assert len(report.missing_files) == 2
    assert report.n_total == 0


def test_state_2_files_exist_zero_entries(tmp_path):
    """Files present but contain no entries with source_published_date."""
    f = tmp_path / "x.json"
    f.write_text(json.dumps({
        "_metadata": {"version": 1, "notes": "no calibrated rows"},
    }))
    report = audit_calibration_files([f])
    assert report.missing_files == ()
    # No keys with source_published_date → 0 entries.
    assert report.n_total == 0


def test_state_3_skeleton_with_unfilled_rows(tmp_path):
    """Template-generator output: rows exist but source_published_date
    is empty strings → high n_unparseable / n_total ratio."""
    f = tmp_path / "skel.json"
    f.write_text(json.dumps({
        "row_1": {"source_published_date": "", "p_admit": None},
        "row_2": {"source_published_date": "", "p_admit": None},
        "row_3": {"source_published_date": "", "p_admit": None},
        "row_4": {"source_published_date": "2024-09-01", "p_admit": 0.22},
    }))
    report = audit_calibration_files([f], today=date(2025, 9, 1))
    assert report.missing_files == ()
    assert report.n_total == 4
    assert report.n_unparseable == 3
    # 75% unparseable — operator-diagnostic CLI fires the warning.
    assert report.n_unparseable >= report.n_total * 0.5


def test_state_3_fully_unfilled_skeleton(tmp_path):
    """Every row empty → 100% unparseable. Worst-case post-emitter state."""
    f = tmp_path / "skel.json"
    f.write_text(json.dumps({
        f"row_{i}": {"source_published_date": "", "p_admit": None}
        for i in range(20)
    }))
    report = audit_calibration_files([f], today=date(2025, 9, 1))
    assert report.n_total == 20
    assert report.n_unparseable == 20


def test_fully_calibrated_state_does_not_trigger_warnings(tmp_path):
    """Every row has source_published_date → audit produces age values,
    not unparseable counts."""
    f = tmp_path / "calibrated.json"
    f.write_text(json.dumps({
        f"row_{i}": {
            "source_published_date": "2024-09-01",
            "p_admit": 0.22,
            "source": "https://example.org/lottery-2024.pdf",
        }
        for i in range(5)
    }))
    report = audit_calibration_files([f], today=date(2025, 9, 1))
    assert report.missing_files == ()
    assert report.n_total == 5
    assert report.n_unparseable == 0
    assert report.max_age_days() == 365


def test_dict_output_carries_diagnostic_fields(tmp_path):
    """The validation/{date}_staleness.json carries all the fields the
    CLI's warning logic depends on."""
    missing = tmp_path / "missing.json"
    report = audit_calibration_files([missing])
    d = report.to_dict()
    assert "missing_files" in d
    assert "file_presence" in d
    assert "n_total" in d
    assert "n_unparseable" in d
