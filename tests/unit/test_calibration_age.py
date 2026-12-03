"""Tests for Φ4.5 (workstream K.1) calibration-staleness audit.

Covers:
- Missing calibration JSON files → empty audit (no-op)
- Flat `{key: entry}` JSON shape (charter_padmit-style)
- Nested `{key: {tier: entry}}` JSON shape (top_hs_padmit-style)
- Per-entry age computed against an injected `today` date
- Unparseable / missing source_published_date → age = -1, counted in
  n_unparseable but not n_warn/n_fail
- StalenessReport.n_warn / n_fail / max_age_days arithmetic at boundaries
- write_audit_report writes the JSON to validation/{date}_staleness.json
- fails_audit returns True iff any entry exceeds fail_days
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from src.scoring.schools.calibration_age import (
    StalenessReport,
    audit_calibration_files,
    fails_audit,
    write_audit_report,
)


# ---------------------------------------------------------------------------
# Fixtures: hand-built temp calibration JSONs
# ---------------------------------------------------------------------------


def _write_flat_calibration(path: Path, entries: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, indent=2))
    return path


def _write_nested_calibration(path: Path, entries: dict) -> Path:
    """top_hs_padmit shape: {school: {tier: {p_admit, source_published_date, ...}}}."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, indent=2))
    return path


# ---------------------------------------------------------------------------
# Empty-state behavior
# ---------------------------------------------------------------------------


def test_audit_with_no_files_yields_empty_report(tmp_path):
    """Calibration JSONs don't exist yet (pre-Φ4 / pre-Φ5). The audit must
    not crash — it returns an empty report so the cron + per-listing
    surfacing both no-op until data lands."""
    files = [tmp_path / "missing_a.json", tmp_path / "missing_b.json"]
    report = audit_calibration_files(files, today=date(2026, 5, 17))
    assert report.n_total == 0
    assert report.n_warn == 0
    assert report.n_fail == 0
    assert report.max_age_days() is None
    assert not fails_audit(report)


# ---------------------------------------------------------------------------
# Flat-shape parsing
# ---------------------------------------------------------------------------


def test_audit_flat_shape_charter_padmit(tmp_path):
    """charter_padmit.json shape: {cds: {p_admit, source_published_date, ...}}."""
    path = _write_flat_calibration(tmp_path / "charter_padmit.json", {
        "CDS-A": {"p_admit": 0.10, "source_published_date": "2025-09-01",
                  "year": 2025, "source": "SDCOE oversight memo",
                  "confidence": "high"},
        "CDS-B": {"p_admit": 0.15, "source_published_date": "2024-03-01",
                  "year": 2024, "source": "school annual report",
                  "confidence": "medium"},
    })
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.n_total == 2
    by_key = {e.key: e for e in report.entries}
    # 2026-05-17 minus 2025-09-01 = 258 days
    assert by_key["CDS-A"].age_days == 258
    # 2026-05-17 minus 2024-03-01 = 807 days
    assert by_key["CDS-B"].age_days == 807


# ---------------------------------------------------------------------------
# Nested-shape parsing
# ---------------------------------------------------------------------------


def test_audit_nested_shape_top_hs_padmit(tmp_path):
    """top_hs_padmit.json shape: {school: {tier: {p_admit, source_published_date}}}."""
    path = _write_nested_calibration(tmp_path / "top_hs_padmit.json", {
        "CCA": {
            "T1": {"p_admit": 1.0, "source_published_date": "2025-09-01",
                   "year": 2025, "source": "SDUHSD published map"},
            "T2": {"p_admit": 0.20, "source_published_date": "2025-08-15",
                   "year": 2025, "source": "SDUHSD school choice report"},
        },
        "TP": {
            "T1": {"p_admit": 1.0, "source_published_date": "2024-09-01",
                   "year": 2024, "source": "SDUHSD published map"},
        },
    })
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.n_total == 3
    keys = {e.key for e in report.entries}
    assert "CCA::T1" in keys
    assert "CCA::T2" in keys
    assert "TP::T1" in keys


# ---------------------------------------------------------------------------
# Threshold arithmetic
# ---------------------------------------------------------------------------


def test_n_warn_and_n_fail_thresholds(tmp_path):
    """Entries are classified per the §G matrix."""
    path = _write_flat_calibration(tmp_path / "charter_padmit.json", {
        "fresh":      {"source_published_date": "2026-04-01"},  # ~46 days
        "warn_only":  {"source_published_date": "2025-01-15"},  # ~487 days (>400, <730)
        "failed":     {"source_published_date": "2024-01-01"},  # ~867 days (>730)
        "unparseable": {"source_published_date": "garbage"},
    })
    report = audit_calibration_files(
        [path], today=date(2026, 5, 17),
        warn_days=400, fail_days=730,
    )
    assert report.n_total == 4
    assert report.n_warn == 1
    assert report.n_fail == 1
    assert report.n_unparseable == 1
    assert fails_audit(report) is True


def test_warn_only_reports_no_fail(tmp_path):
    """If everything is in the warn zone, fails_audit returns False."""
    path = _write_flat_calibration(tmp_path / "charter_padmit.json", {
        "x": {"source_published_date": "2025-01-15"},  # ~487 days
    })
    report = audit_calibration_files(
        [path], today=date(2026, 5, 17),
        warn_days=400, fail_days=730,
    )
    assert report.n_warn == 1
    assert report.n_fail == 0
    assert fails_audit(report) is False


def test_max_age_days_excludes_unparseable(tmp_path):
    """max_age_days returns max of parseable ages, ignoring -1 unparseables."""
    path = _write_flat_calibration(tmp_path / "x.json", {
        "a": {"source_published_date": "2025-09-01"},  # ~258 days
        "b": {"source_published_date": "2024-03-01"},  # ~807 days
        "c": {"source_published_date": ""},            # unparseable
    })
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.max_age_days() == 807


def test_max_age_days_none_when_no_parseable_entries(tmp_path):
    path = _write_flat_calibration(tmp_path / "x.json", {
        "a": {"source_published_date": ""},
    })
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.max_age_days() is None


# ---------------------------------------------------------------------------
# Output / cron behavior
# ---------------------------------------------------------------------------


def test_write_audit_report_creates_dated_file(tmp_path):
    report = StalenessReport(entries=(), warn_days=400, fail_days=730)
    out = write_audit_report(report, log_dir=tmp_path, today=date(2026, 5, 17))
    assert out == tmp_path / "2026-05-17_staleness.json"
    assert out.exists()
    data = json.loads(out.read_text())
    assert data["n_total"] == 0
    assert data["warn_days"] == 400
    assert data["fail_days"] == 730


def test_audit_handles_malformed_json(tmp_path):
    """A calibration JSON that fails to parse is treated as 'no entries' —
    the audit logs a warning and continues."""
    path = tmp_path / "broken.json"
    path.write_text("{not valid json")
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.n_total == 0


def test_audit_skips_non_dict_top_level(tmp_path):
    """A JSON file whose top level is a list (not a dict) is skipped."""
    path = tmp_path / "weird.json"
    path.write_text(json.dumps(["a", "b"]))
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.n_total == 0


def test_audit_skips_entries_without_required_fields(tmp_path):
    """Top-level keys whose values lack year/source_published_date and whose
    sub-values also lack them are skipped (not counted)."""
    path = _write_flat_calibration(tmp_path / "x.json", {
        "metadata": {"version": 1, "comment": "no date here"},
        "valid": {"source_published_date": "2025-09-01"},
    })
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.n_total == 1
    assert report.entries[0].key == "valid"


# ---------------------------------------------------------------------------
# File-level fallback (magnet_padmit / audition_base_rates pattern).
# These shipped files carry only a top-level `_curated_date` and no
# per-entry source_published_date stamps; pre-2026-05-19 they were
# silently absent from the audit. The fallback synthesizes one
# `__file_level__` entry per file so the file is included.
# ---------------------------------------------------------------------------


def test_audit_file_level_curated_date_yields_synthetic_entry(tmp_path):
    """A file with no per-entry dates but a top-level `_curated_date`
    contributes one __file_level__ entry. Mirrors the
    magnet_padmit.json / audition_base_rates.json shape: the curation
    cycle for these files is per-file (single re-curation) rather
    than per-row, so a single file-level age is the right granularity."""
    path = _write_flat_calibration(tmp_path / "magnet.json", {
        "_schema_version": "1",
        "_curated_date": "2025-09-01",
        "_workstream": "...",
        "by_cds": {
            "37683380107078": {"school_name": "X", "p_admit": 0.3},
        },
    })
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.n_total == 1
    e = report.entries[0]
    assert e.key == "__file_level__"
    assert e.source_published_date == "2025-09-01"
    assert e.age_days == (date(2026, 5, 17) - date(2025, 9, 1)).days


def test_file_level_entry_warn_threshold(tmp_path):
    """A file-level entry past warn_days but before fail_days must
    appear in n_warn (not n_fail). Confirms the synthesized
    __file_level__ entry participates correctly in the warn/fail
    bucketing — pre-fix, the file-level code path wasn't exercised
    against threshold transitions, so a synthesizer bug that produced
    age=-1 (unparseable) or skipped the threshold compare would
    silently route the operator's warning past them.

    Construction: today=2026-05-17, _curated_date=2025-01-01 →
    age=501 days. With defaults warn=400, fail=730, that's WARN."""
    path = _write_flat_calibration(tmp_path / "magnet.json", {
        "_curated_date": "2025-01-01",
        "by_cds": {"X": {"school_name": "X", "p_admit": 0.3}},
    })
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.n_total == 1
    assert report.n_warn == 1, (
        f"file-level age=501d (warn=400, fail=730) should be n_warn=1; "
        f"got n_warn={report.n_warn}, n_fail={report.n_fail}, "
        f"n_unparseable={report.n_unparseable}"
    )
    assert report.n_fail == 0


def test_file_level_entry_fail_threshold(tmp_path):
    """A file-level entry past fail_days must appear in n_fail and
    cause the audit to fail. Same threshold-participation guard as
    the warn test, but for the harder failure mode (operator-facing
    nonzero exit from check_calibration_staleness.py)."""
    path = _write_flat_calibration(tmp_path / "audition.json", {
        "_curated_date": "2023-01-01",  # ~2.5 years old
        "by_name": {"X": 0.25},
    })
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.n_total == 1
    assert report.n_fail == 1, (
        f"file-level age >730d should be n_fail=1; "
        f"got n_warn={report.n_warn}, n_fail={report.n_fail}"
    )
    assert fails_audit(report)


def test_audit_file_level_fallback_does_not_override_per_entry(tmp_path):
    """When a file has BOTH a top-level _curated_date AND per-entry
    dates, the per-entry walk wins (yields the real entries) and the
    file-level synthetic entry is suppressed. Otherwise we'd
    double-count: file-level age + per-entry ages."""
    path = _write_flat_calibration(tmp_path / "hybrid.json", {
        "_curated_date": "2020-01-01",  # very stale file-level
        "entry_a": {"source_published_date": "2025-09-01"},
        "entry_b": {"source_published_date": "2025-09-02"},
    })
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.n_total == 2
    keys = {e.key for e in report.entries}
    assert keys == {"entry_a", "entry_b"}
    assert "__file_level__" not in keys, (
        "file-level fallback must NOT fire when per-entry dates yielded"
    )


def test_audit_file_level_fallback_skips_missing_curated_date(tmp_path):
    """When a file has neither per-entry dates nor a top-level
    _curated_date, the audit contributes zero entries (no false
    'undated' synthetic entry)."""
    path = _write_flat_calibration(tmp_path / "dateless.json", {
        "_schema_version": "1",
        "by_cds": {"X": {"p_admit": 0.5}},
    })
    report = audit_calibration_files([path], today=date(2026, 5, 17))
    assert report.n_total == 0


# ---------------------------------------------------------------------------
# File-presence tracking (operator-diagnostic gap fix).
# ---------------------------------------------------------------------------


def test_audit_tracks_missing_files(tmp_path):
    """Missing calibration files are surfaced via `missing_files`."""
    present = tmp_path / "present.json"
    present.write_text(json.dumps({"x": {"source_published_date": "2024-09-01"}}))
    missing = tmp_path / "missing.json"
    report = audit_calibration_files(
        [present, missing], today=date(2025, 9, 1)
    )
    assert str(missing) in report.missing_files
    assert str(present) not in report.missing_files
    # Total entries still reflects present-file content only.
    assert report.n_total == 1


def test_audit_file_presence_pairs(tmp_path):
    """`file_presence` carries (path, bool) pairs for every input file."""
    a = tmp_path / "a.json"
    a.write_text("{}")
    b = tmp_path / "b.json"  # doesn't exist
    report = audit_calibration_files([a, b])
    presence_map = dict(report.file_presence)
    assert presence_map[str(a)] is True
    assert presence_map[str(b)] is False


def test_audit_dict_output_includes_missing_files(tmp_path):
    """to_dict surfaces missing_files so the validation JSON is informative."""
    missing = tmp_path / "nope.json"
    report = audit_calibration_files([missing])
    out = report.to_dict()
    assert "missing_files" in out
    assert str(missing) in out["missing_files"]
    assert "file_presence" in out


def test_audit_all_files_present_no_missing_warning(tmp_path):
    """When every file exists, missing_files is an empty tuple."""
    p1 = tmp_path / "a.json"
    p2 = tmp_path / "b.json"
    p1.write_text("{}")
    p2.write_text("{}")
    report = audit_calibration_files([p1, p2])
    assert report.missing_files == ()
