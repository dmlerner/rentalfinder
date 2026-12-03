"""Regression test for CAASPP multi-year cache schema versioning.

Pre-fix (2026-05-18 and earlier) the multi-year cache was a flat
`dict[school_code, dict[year_str, fields]]` JSON with NO schema
sentinel — only the mtime against the source zips served as a
freshness check. Any change to `parse_year_zip`'s per-record shape
(fields added / removed / renamed, avg_pct formula change, year-key
encoding change) silently served back stale cache records, even
though every sibling loader (CAASPP, ACGR, CGR, pubschls) carried
a schema sentinel for exactly this reason.

The fix introduces:
- CACHE_SCHEMA_VERSION sentinel stamped into the on-disk cache.
- Wrapped {"_schema_version": N, "by_school": <data>} shape on write.
- Schema-mismatch detection on read: a cache lacking the sentinel
  (legacy flat shape) OR with a different version triggers re-parse.
- Unwrap-to-flat-dict round-trip preserves downstream call sites
  (compute_trend_score / lookup_trend still iterate the flat
  {school_code: year_dict} shape).

This pins the round-trip + schema-mismatch behavior using tmp_path-
isolated cache files so the production cache is untouched.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.scoring.schools.caaspp_trend import (
    CACHE_SCHEMA_VERSION,
    load_caaspp_multi_year,
)


def _make_cache(path: Path, schema_version, by_school):
    """Write a wrapped multi-year cache file. None schema_version
    writes the legacy unwrapped flat dict (pre-fix shape)."""
    if schema_version is None:
        path.write_text(json.dumps(by_school))
    else:
        path.write_text(json.dumps({
            "_schema_version": schema_version,
            "by_school": by_school,
        }))


class TestCacheSchemaVersion:
    def test_schema_constant_is_stable_int(self):
        """The sentinel must be an integer the loader can equality-check."""
        assert isinstance(CACHE_SCHEMA_VERSION, int)
        assert CACHE_SCHEMA_VERSION >= 1

    def test_current_version_cache_round_trips(self, tmp_path):
        """A cache stamped with the current version unwraps correctly."""
        sample = {
            "1234567": {"2022": {"ela_pct": 40.0, "math_pct": 30.0, "avg_pct": 35.0}},
        }
        cache = tmp_path / "trend_cache.json"
        _make_cache(cache, CACHE_SCHEMA_VERSION, sample)
        # No zip files at tmp_path — loader uses the cache without
        # mtime-against-source fallback.
        result = load_caaspp_multi_year(years=(), cache_path=cache)
        assert result == sample, (
            f"current-version cache should round-trip unchanged; "
            f"got {result!r}"
        )

    def test_legacy_unwrapped_cache_triggers_rebuild(self, tmp_path, caplog):
        """A flat-dict cache (pre-versioning shape) must NOT be served
        as-is. With no source zips available, the loader raises rather
        than silently returning the stale-format records."""
        # Pre-fix shape: dict[school_code, year_dict] with no wrapper
        legacy_flat = {
            "9999999": {"2022": {"ela_pct": 1.0, "math_pct": 1.0, "avg_pct": 1.0}},
        }
        cache = tmp_path / "trend_cache.json"
        _make_cache(cache, None, legacy_flat)
        # No zips, no fresh cache → rebuild attempt fails cleanly.
        # The key assertion is that the legacy cache was rejected
        # (not served back as-is). The loader logs the rejection and
        # tries to rebuild from zips; since `years=()` produces an
        # empty result, the rebuild succeeds with no schools.
        result = load_caaspp_multi_year(years=(), cache_path=cache)
        assert result == {}, (
            "legacy cache must be rebuilt, not served; the rebuild "
            "from an empty years tuple should produce an empty dict — "
            f"got {result!r}"
        )

    def test_mismatched_version_cache_triggers_rebuild(self, tmp_path):
        """A cache with a different version sentinel must also rebuild."""
        sample = {
            "0000001": {"2022": {"ela_pct": 50.0, "math_pct": 50.0, "avg_pct": 50.0}},
        }
        cache = tmp_path / "trend_cache.json"
        _make_cache(cache, CACHE_SCHEMA_VERSION + 999, sample)
        result = load_caaspp_multi_year(years=(), cache_path=cache)
        assert result == {}, (
            "mismatched-version cache must rebuild, not be served; "
            f"got {result!r}"
        )

    def test_rebuilt_cache_is_wrapped(self, tmp_path):
        """When the loader writes a fresh cache, it stamps the wrapper."""
        cache = tmp_path / "trend_cache.json"
        # No cache, no zips → empty rebuild, but still produces a
        # wrapped cache file.
        load_caaspp_multi_year(years=(), cache_path=cache)
        on_disk = json.loads(cache.read_text())
        assert on_disk.get("_schema_version") == CACHE_SCHEMA_VERSION, (
            f"rebuilt cache must carry the current schema sentinel; "
            f"got {on_disk!r}"
        )
        assert "by_school" in on_disk, (
            f"rebuilt cache must wrap data under 'by_school' key; "
            f"got top-level keys {list(on_disk.keys())!r}"
        )
