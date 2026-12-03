"""Unit tests for tests/_school_data_helpers.school_data_loadable.

The helper underpins the `_have_data` / `pytestmark.skipif` gating in
13 schools-related test files. A bug in its cache-file mapping would
silently change which tests run on which machines.
"""

from __future__ import annotations

from pathlib import Path

from tests._school_data_helpers import _CACHE_MAP, school_data_loadable


# ---------------------------------------------------------------------------
# Behavior — raw / cache presence combinations.


def test_returns_true_when_raw_present(tmp_path, monkeypatch):
    """Raw file present, cache mapping unused → True."""
    raw = tmp_path / "raw.txt"
    raw.touch()
    # Path isn't in _CACHE_MAP so the cache fallback won't trigger; the
    # raw-existence check alone must pass.
    assert school_data_loadable(raw) is True


def test_returns_false_when_neither_raw_nor_cache(tmp_path):
    """Both files missing → False."""
    raw = tmp_path / "nothing.txt"
    assert school_data_loadable(raw) is False


def test_returns_true_when_cache_only(tmp_path, monkeypatch):
    """The bug fix: raw missing, parsed cache present → True.

    Patches _CACHE_MAP so the test doesn't depend on the real cache
    paths in `.school_data_cache/`.
    """
    raw_path = tmp_path / "pubschls.txt"  # doesn't exist
    cache_path = tmp_path / "pubschls_parsed.json"
    cache_path.touch()
    monkeypatch.setitem(_CACHE_MAP, str(raw_path), str(cache_path))
    assert school_data_loadable(raw_path) is True


def test_all_must_be_loadable(tmp_path):
    """all(...) semantics: every input path must satisfy the check."""
    present = tmp_path / "present.txt"
    present.touch()
    missing = tmp_path / "missing.txt"
    # Even though one is present, the other forces False.
    assert school_data_loadable(present, missing) is False


def test_empty_args_is_true():
    """Vacuous truth: no paths to check → True."""
    assert school_data_loadable() is True


# ---------------------------------------------------------------------------
# Cache-mapping invariants.


def test_cache_map_keys_are_known_raw_paths():
    """Every key in _CACHE_MAP corresponds to an actual school-data file
    the production loaders consume. Drift here means a test file's
    raw-path argument falls back to raw-only check and the cache-only
    state isn't detected."""
    expected_keys = {
        ".school_data_cache/boundary/sd_county_sabs.gpkg",
        ".school_data_cache/sb_ca2024_all_37_csv_v1.zip",
        ".school_data_cache/sb_ca2022_all_37_csv_v1.zip",
        ".school_data_cache/sb_ca2023_all_37_csv_v1.zip",
        ".school_data_cache/acgr24.txt",
        ".school_data_cache/cgr12mo23.txt",
        ".school_data_cache/pubschls.txt",
    }
    assert set(_CACHE_MAP) == expected_keys


def test_cache_paths_match_real_loader_conventions():
    """The mapped cache paths must match what the production loaders write.

    If acgr_loader.py changes its cache filename, this test catches the
    drift before the test-harness false-negative re-appears.
    """
    # Spot-check the 4 loaders' actual cache-file conventions.
    assert _CACHE_MAP[".school_data_cache/pubschls.txt"] == ".school_data_cache/pubschls_parsed.json"
    assert _CACHE_MAP[".school_data_cache/acgr24.txt"] == ".school_data_cache/acgr_parsed.json"
    assert _CACHE_MAP[".school_data_cache/cgr12mo23.txt"] == ".school_data_cache/cgr12mo23_parsed.json"
    assert _CACHE_MAP[".school_data_cache/sb_ca2024_all_37_csv_v1.zip"] == ".school_data_cache/caaspp_parsed.json"
    # SABS has no separate cache.
    assert _CACHE_MAP[".school_data_cache/boundary/sd_county_sabs.gpkg"] is None


def test_sabs_with_no_cache_falls_back_to_raw_check(tmp_path, monkeypatch):
    """SABS maps to None in _CACHE_MAP — only raw existence matters."""
    raw = tmp_path / "sd_county_sabs.gpkg"
    monkeypatch.setitem(_CACHE_MAP, str(raw), None)
    assert school_data_loadable(raw) is False
    raw.touch()
    assert school_data_loadable(raw) is True
