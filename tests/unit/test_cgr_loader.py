"""Tests for cgr_loader cache schema versioning + shared-normalizer unification.

The migration from the cgr-local `_normalize_name` to the shared
`name_normalizer.normalize_school_name` changed the parse output's
key format (e.g., "Del Lago Academy - Campus of Applied Science"
keys under the full descriptor instead of "del lago"). A pre-v2
cache must be rejected and re-parsed rather than served back with
stale keys that won't match new lookups.
"""
from __future__ import annotations

import json

import pytest

from src.scoring.schools.cgr_loader import (
    CACHE_SCHEMA_VERSION,
    _cache_has_current_schema,
    load_cgr,
    lookup_school_cgr,
)
from src.scoring.schools.name_normalizer import normalize_school_name


class TestCacheSchemaCheck:
    def test_current_schema_passes(self):
        assert _cache_has_current_schema({
            "_schema_version": CACHE_SCHEMA_VERSION,
            "schools": {},
            "districts": {},
        })

    def test_missing_version_rejected(self):
        # Pre-v2 caches have no _schema_version sentinel.
        assert not _cache_has_current_schema({
            "schools": {"old key": {}},
            "districts": {},
        })

    def test_old_version_rejected(self):
        assert not _cache_has_current_schema({
            "_schema_version": 1,
            "schools": {},
            "districts": {},
        })


class TestSharedNormalizerKeying:
    """Parse output uses the shared normalizer's key format.

    Pre-migration, CGR keyed Del Lago Academy under "del lago"; post-
    migration it keys under "del lago academy - campus of applied science"
    matching CAASPP/ACGR/pubschls.
    """

    def test_parse_output_keys_match_shared_normalizer(self, tmp_path):
        # Synthesize a minimal CGR row file
        cgr_txt = tmp_path / "cgr_synthetic.txt"
        # Header line: just the columns the parser needs
        header = "\t".join([
            "AcademicYear", "AggregateLevel", "CountyCode", "DistrictCode",
            "SchoolCode", "SchoolName", "DistrictName", "CharterSchool",
            "ReportingCategory", "CompleterType",
            "High School Completers",
            "Enrolled In College - Total (12 Months)",
            "College Going Rate - Total (12 Months)",
            "Enrolled UC (12 Months)",
            "Enrolled CSU (12 Months)",
            "Enrolled CCC (12 Months)",
            "Enrolled In-State Private (2 and 4 Year) (12 Months)",
            "Enrolled Out-of-State 4-Year College (Public/Private) (12 Months)",
            "Enrolled Out-of-State 2-Year College (Public/Private) (12 Months)",
            "Not Enrolled In College (12 Months)",
        ])

        def row(name: str, n: int = 50) -> str:
            return "\t".join([
                "2022-23", "S", "37", "1234567", "1234567000001",
                name, "Test District", "N", "TA", "AGY",
                str(n), str(n // 2), "50", "10", "10", "10", "5", "5", "0", "10",
            ])

        cgr_txt.write_text("\n".join([
            header,
            row("Del Lago Academy - Campus of Applied Science"),
            row("Canyon Crest Academy"),
            row("La Jolla High"),
        ]))

        cache_path = tmp_path / "cgr_parsed.json"
        cgr = load_cgr(txt_path=cgr_txt, cache_path=cache_path)

        # Keys must match the shared normalizer's output, not the legacy
        # cgr-local short form.
        keys = set(cgr["schools"].keys())
        assert "del lago academy - campus of applied science" in keys, (
            f"Del Lago Academy keyed differently from shared normalizer: {keys}"
        )
        assert "del lago" not in keys, (
            "Found legacy cgr-local key 'del lago' — migration is incomplete"
        )
        assert "canyon crest" in keys
        assert "la jolla" in keys

    def test_lookup_via_canonical_full_name(self, tmp_path):
        cgr = {
            "_schema_version": CACHE_SCHEMA_VERSION,
            "schools": {
                normalize_school_name("Del Lago Academy - Campus of Applied Science"): {
                    "school_name": "Del Lago Academy - Campus of Applied Science",
                    "four_year_rate": 41.8,
                },
            },
            "districts": {},
        }
        r = lookup_school_cgr(cgr, "Del Lago Academy - Campus of Applied Science")
        assert r is not None
        assert r["school_name"] == "Del Lago Academy - Campus of Applied Science"

    def test_lookup_via_full_suffix_normalizes_correctly(self, tmp_path):
        cgr = {
            "_schema_version": CACHE_SCHEMA_VERSION,
            "schools": {
                normalize_school_name("La Jolla High"): {
                    "school_name": "La Jolla High",
                    "four_year_rate": 75.2,
                },
            },
            "districts": {},
        }
        # Both forms should resolve since shared normalizer strips both.
        assert lookup_school_cgr(cgr, "La Jolla High") is not None
        assert lookup_school_cgr(cgr, "La Jolla High School") is not None


class TestCacheInvalidation:
    def test_stale_pre_v2_cache_triggers_reparse(self, tmp_path):
        """A cache without _schema_version is treated as legacy and re-parsed."""
        cgr_txt = tmp_path / "cgr.txt"
        cgr_txt.write_text("AcademicYear\tAggregateLevel\tCountyCode\n")  # minimal valid

        cache_path = tmp_path / "cgr_parsed.json"
        # Write a "legacy" cache that has no schema version, with the old
        # key format
        cache_path.write_text(json.dumps({
            "schools": {"del lago": {"school_name": "legacy", "four_year_rate": 99.0}},
            "districts": {},
        }))
        # Set cache mtime newer than the txt so the mtime check would
        # normally short-circuit
        import os
        st = cgr_txt.stat()
        os.utime(cache_path, (st.st_atime + 10, st.st_mtime + 10))

        cgr = load_cgr(txt_path=cgr_txt, cache_path=cache_path)
        # Stale legacy cache was rejected; fresh parse returns empty schools
        # (no valid rows in synthetic file).
        assert cgr.get("_schema_version") == CACHE_SCHEMA_VERSION
        assert "del lago" not in cgr["schools"], (
            "Stale legacy cache was served back instead of re-parsed"
        )

    def test_fresh_cache_loads_from_disk(self, tmp_path):
        """A cache with current schema version + mtime ≥ txt is served from disk."""
        cgr_txt = tmp_path / "cgr.txt"
        cgr_txt.write_text("AcademicYear\tAggregateLevel\tCountyCode\n")

        cache_path = tmp_path / "cgr_parsed.json"
        cache_path.write_text(json.dumps({
            "_schema_version": CACHE_SCHEMA_VERSION,
            "schools": {"la jolla": {"school_name": "La Jolla High", "four_year_rate": 75.2}},
            "districts": {},
        }))
        import os
        st = cgr_txt.stat()
        os.utime(cache_path, (st.st_atime + 10, st.st_mtime + 10))

        cgr = load_cgr(txt_path=cgr_txt, cache_path=cache_path)
        assert lookup_school_cgr(cgr, "La Jolla High") is not None
        assert lookup_school_cgr(cgr, "La Jolla High")["four_year_rate"] == 75.2
