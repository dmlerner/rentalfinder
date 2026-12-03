"""Smoke tests for scripts/extract_sd_county_sabs.py.

The script's job is to regenerate `.school_data_cache/boundary/
sd_county_sabs.gpkg` from raw inputs. The end-to-end extraction
needs the full SABS shapefile + geopandas; we don't run that here.

We DO smoke-test the pure-Python `collect_sd_county_districts`
crosswalk function because:
  - it's the only piece operators can break without immediately
    seeing GeoPackage errors (the bad output would be a smaller-
    than-expected GPKG and reduced boundary coverage);
  - it's pure CSV parsing — easy to test against the real pubschls
    file on disk;
  - it's the load-bearing logic that decides which NCES LEAIDs
    survive the filter.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Make the script importable
_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(_SCRIPTS_DIR))

import extract_sd_county_sabs  # noqa: E402


@pytest.fixture(scope="module")
def pubschls_path():
    p = Path(".school_data_cache/pubschls.txt")
    if not p.exists():
        pytest.skip(f"{p} not on disk — script test requires real pubschls.txt")
    return p


def test_collects_san_diego_district_crosswalk(pubschls_path):
    """The crosswalk should yield ≥30 districts and ≤60 — SD county has
    ~42 public-school districts; the headroom guards against accidental
    inclusion of non-SD counties OR an empty-result silent failure."""
    out = extract_sd_county_sabs.collect_sd_county_districts(pubschls_path)
    assert isinstance(out, dict)
    assert 30 <= len(out) <= 60, (
        f"Expected ~42 SD-county NCES districts; got {len(out)}. "
        f"Sample: {dict(list(out.items())[:5])}"
    )


def test_crosswalk_keys_are_nces_leaid_format(pubschls_path):
    """LEAIDs are 7-digit numeric strings (state-prefix + 5-digit LEA)."""
    out = extract_sd_county_sabs.collect_sd_county_districts(pubschls_path)
    bad = [k for k in out if not (k.isdigit() and len(k) == 7)]
    assert not bad, f"Non-7-digit-numeric LEAID keys: {bad[:5]}"


def test_crosswalk_contains_canonical_sd_county_districts(pubschls_path):
    """Sanity check: known SD-county districts must appear in the crosswalk."""
    out = extract_sd_county_sabs.collect_sd_county_districts(pubschls_path)
    names = set(out.values())
    canonical = {
        "San Diego Unified",
        "Poway Unified",
        "San Dieguito Union High",
        "Carlsbad Unified",
        "Vista Unified",
        "Springfield Union",
        "Bonsall Unified",
    }
    missing = canonical - names
    assert not missing, (
        f"These canonical SD-county districts are missing from the "
        f"crosswalk: {missing}. The pubschls County='San Diego' filter "
        f"may have stopped matching their records."
    )


def test_level_name_mapping_covers_documented_codes():
    """Φ14 / B.3+B.4 + Φ9 keying depends on level_name ∈
    {elementary, middle, high, other}. Verify the script's mapping
    table covers the canonical SABS level codes 1/2/3."""
    m = extract_sd_county_sabs._LEVEL_NAME_BY_CODE
    assert m.get("1") == "elementary"
    assert m.get("2") == "middle"
    assert m.get("3") == "high"
