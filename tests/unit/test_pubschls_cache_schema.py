"""Regression test for pubschls cache schema versioning.

Pre-fix the cache file was a flat `dict[cds, record]` JSON with no
schema sentinel. Any change to `parse_pubschls`'s per-record shape OR
the upstream `_level_from_grades` / SOC filter logic required manual
cache deletion — otherwise the loader served back the pre-fix records
without re-parsing.

The fix introduces:
- CACHE_SCHEMA_VERSION sentinel stamped into the on-disk cache.
- _cache_has_current_schema rejects any cache lacking the sentinel
  (legacy flat shape) or whose version differs from the current.
- load_pubschls unwraps the v2 schools sub-dict so downstream
  consumers see the same flat dict (iteration semantics preserved).

These tests pin that round-trip + schema-mismatch behavior using a
tmp_path-isolated cache file so the production cache is untouched.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.scoring.schools.pubschls_loader import (
    CACHE_SCHEMA_VERSION,
    _cache_has_current_schema,
    load_pubschls,
)


def _make_record(cds: str, name: str = "Sample School") -> dict:
    """One pubschls record with every field current consumers expect."""
    return {
        "cds": cds,
        "ncessch": "12345",
        "district_code": "0691030",
        "school_name": name,
        "district_name": "Sample USD",
        "city": "San Diego",
        "zip": "92101",
        "lat": 32.7,
        "lon": -117.1,
        "charter": False,
        "magnet": False,
        "level": "high",
        "gs_served": "9-12",
        "soc_type": "High Schools (Public)",
        "doc": "54",
        "doc_type": "Unified School District",
        "funding_type": "Directly funded",
        "eilcode": "HS",
        "eilname": "High School",
    }


# ---------------------------------------------------------------------------
# Schema check semantics.

def test_schema_check_accepts_wrapped_current_version():
    cached = {
        "_schema_version": CACHE_SCHEMA_VERSION,
        "schools": {"37681063730058": _make_record("37681063730058")},
    }
    assert _cache_has_current_schema(cached) is True


def test_schema_check_rejects_legacy_flat_shape():
    """A pre-versioning cache was a flat dict[cds, record] with no
    `_schema_version` key. The schema check must reject it so the
    loader re-parses with current logic."""
    flat = {"37681063730058": _make_record("37681063730058")}
    assert _cache_has_current_schema(flat) is False


def test_schema_check_rejects_wrong_version():
    cached = {
        "_schema_version": CACHE_SCHEMA_VERSION - 1,
        "schools": {"37681063730058": _make_record("37681063730058")},
    }
    assert _cache_has_current_schema(cached) is False


def test_schema_check_rejects_missing_required_fields():
    """Belt-and-suspenders: a v2 wrapper whose records lack the Φ3 C.0
    fields (e.g., manual edit / hand-rolled fixture) must also fail."""
    bad_record = _make_record("37681063730058")
    del bad_record["funding_type"]
    cached = {
        "_schema_version": CACHE_SCHEMA_VERSION,
        "schools": {"37681063730058": bad_record},
    }
    assert _cache_has_current_schema(cached) is False


def test_schema_check_handles_empty_or_malformed():
    assert _cache_has_current_schema({}) is True
    assert _cache_has_current_schema("not a dict") is False  # type: ignore[arg-type]
    assert _cache_has_current_schema({"_schema_version": CACHE_SCHEMA_VERSION}) is False


# ---------------------------------------------------------------------------
# End-to-end: load_pubschls reads a v2-wrapped cache and returns the
# unwrapped schools sub-dict.

def test_load_pubschls_unwraps_v2_cache(tmp_path: Path):
    """When a wrapped cache exists and the txt is older, load_pubschls
    returns the unwrapped schools sub-dict so consumers iterate
    records, not the sentinel key."""
    cache_path = tmp_path / "pubschls_parsed.json"
    txt_path = tmp_path / "pubschls.txt"
    txt_path.write_text("placeholder\n")
    # Make cache newer than txt so the fresh-cache short-circuit fires.
    cached = {
        "_schema_version": CACHE_SCHEMA_VERSION,
        "schools": {"37681063730058": _make_record("37681063730058")},
    }
    cache_path.write_text(json.dumps(cached))
    import os, time
    older = time.time() - 60
    os.utime(txt_path, (older, older))

    # Clear the lru_cache so we get a fresh load with these paths.
    load_pubschls.cache_clear()
    out = load_pubschls(txt_path=txt_path, cache_path=cache_path)
    assert "_schema_version" not in out, (
        "load_pubschls returned the wrapped dict instead of unwrapped schools — "
        "downstream iteration over pubschls.values() would see the sentinel int "
        "and crash on `s['level']` access"
    )
    assert "37681063730058" in out
    assert out["37681063730058"]["school_name"] == "Sample School"


def test_load_pubschls_re_parses_when_cache_is_legacy_flat(tmp_path: Path):
    """When the on-disk cache is the legacy flat shape (no version
    sentinel) AND the raw txt exists, load_pubschls should reject the
    cache and re-parse from txt. Verified by checking that the
    written-back cache file gains the v2 wrapper."""
    cache_path = tmp_path / "pubschls_parsed.json"
    txt_path = tmp_path / "pubschls.txt"
    # Minimal pubschls.txt: header + one Active SD-county HS row.
    # Tab-delimited per the parser; column order matches CDE's published file.
    # Using only the fields the loader reads.
    headers = [
        "CDSCode", "NCESDist", "NCESSchool", "StatusType",
        "County", "District", "School", "Street",
        "City", "Zip", "Latitude", "Longitude",
        "Charter", "Magnet", "GSserved", "DOC",
        "DOCType", "SOCType", "FundingType", "EILCode", "EILName",
    ]
    row = [
        "37681063730058", "0691030", "12345", "Active",
        "San Diego", "Sample USD", "Sample High", "1 Sample Way",
        "San Diego", "92101", "32.7", "-117.1",
        "N", "N", "9-12", "54",
        "Unified School District", "High Schools (Public)",
        "Directly funded", "HS", "High School",
    ]
    txt_path.write_text("\t".join(headers) + "\n" + "\t".join(row) + "\n")
    # Write a legacy flat cache: ms older than txt so loader prefers re-parsing.
    cache_path.write_text(json.dumps(
        {"37681063730058": _make_record("37681063730058")}
    ))
    import os, time
    older = time.time() - 60
    os.utime(cache_path, (older, older))

    load_pubschls.cache_clear()
    out = load_pubschls(txt_path=txt_path, cache_path=cache_path)

    # Confirm the re-parse wrote a v2-wrapped cache back to disk.
    rewritten = json.loads(cache_path.read_text())
    assert rewritten.get("_schema_version") == CACHE_SCHEMA_VERSION, (
        f"After legacy-cache rejection + re-parse, the new cache file should "
        f"carry _schema_version={CACHE_SCHEMA_VERSION}; got {rewritten.get('_schema_version')!r}"
    )
    assert "37681063730058" in out


@pytest.fixture(autouse=True)
def _clear_load_pubschls_cache():
    """lru_cache is process-level; clear after each test so subsequent
    tests with their own tmp_path-isolated paths get fresh loads."""
    yield
    load_pubschls.cache_clear()


# ---------------------------------------------------------------------------
# "No Data" placeholder filter (v3 schema change).

def test_no_data_placeholder_rows_filtered_at_parse_time(tmp_path: Path):
    """Pubschls includes a district-aggregate row per district with
    CDS ending in '0000000' and School='No Data'. v3 schema filters
    these at parse time so downstream consumers don't need defensive
    school_name=='No Data' guards."""
    from src.scoring.schools.pubschls_loader import parse_pubschls

    txt_path = tmp_path / "pubschls.txt"
    headers = [
        "CDSCode", "NCESDist", "NCESSchool", "StatusType",
        "County", "District", "School", "Street",
        "City", "Zip", "Latitude", "Longitude",
        "Charter", "Magnet", "GSserved", "DOC",
        "DOCType", "SOCType", "FundingType", "EILCode", "EILName",
    ]
    rows = [
        # Real school
        [
            "37681063730058", "0691030", "12345", "Active",
            "San Diego", "Sample USD", "Sample High", "1 Sample Way",
            "San Diego", "92101", "32.7", "-117.1",
            "N", "N", "9-12", "54",
            "Unified School District", "High Schools (Public)",
            "Directly funded", "HS", "High School",
        ],
        # District-aggregate placeholder (CDS ends in 0000000, name="No Data")
        [
            "37681060000000", "0691030", "No Data", "Active",
            "San Diego", "Sample USD", "No Data", "",
            "San Diego", "92101", "32.7", "-117.1",
            "N", "N", "No Data", "",
            "No Data", "No Data",
            "No Data", "No Data", "No Data",
        ],
    ]
    txt_path.write_text(
        "\t".join(headers) + "\n"
        + "\n".join("\t".join(r) for r in rows) + "\n"
    )

    parsed = parse_pubschls(txt_path)
    assert "37681063730058" in parsed, "real school must survive parse"
    assert "37681060000000" not in parsed, (
        "district-aggregate row (CDS ending 0000000, School='No Data') "
        "should be filtered at parse time"
    )
