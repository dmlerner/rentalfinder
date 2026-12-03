"""Integration test for boundary.py + overlay_conflict.

When Φ9 lands top-HS overlay artifacts, `_load_boundaries` will start
returning a geopandas frame whose rows carry the `source` and
`published_date` columns the resolver needs. This test simulates
that future with a synthetic frame so the integration path is locked
in before real overlay data arrives.

The test patches `_load_boundaries` to return a hand-built frame
covering one synthetic address with multiple overlapping polygons
that trigger each conflict-resolution rule.
"""

from __future__ import annotations

import pytest

geopandas = pytest.importorskip("geopandas")
shapely = pytest.importorskip("shapely")
from shapely.geometry import Polygon


def _build_synthetic_frame(rows: list[dict]) -> geopandas.GeoDataFrame:
    """Build a synthetic SABS-shaped GeoDataFrame from row dicts.

    Each row dict needs: schnam, ncessch, leaid, district_name,
    level_name, geometry (shapely Polygon), and optionally
    `source` + `published_date`.
    """
    return geopandas.GeoDataFrame(rows, crs="EPSG:4326")


def _make_square(center_lon: float, center_lat: float, size_deg: float):
    """Make a square polygon centered at (lon, lat) with side length `size_deg`."""
    half = size_deg / 2
    return Polygon([
        (center_lon - half, center_lat - half),
        (center_lon + half, center_lat - half),
        (center_lon + half, center_lat + half),
        (center_lon - half, center_lat + half),
    ])


def _patch_load_boundaries(monkeypatch, frame):
    """Patch the cached _load_boundaries to return our synthetic frame."""
    from src.scoring.schools import boundary

    # The function is wrapped in lru_cache; reset before patching so
    # our patched version is what gets called.
    boundary._load_boundaries.cache_clear()
    monkeypatch.setattr(boundary, "_load_boundaries", lambda *args, **kwargs: frame)


# ---------------------------------------------------------------------------
# Rule 1: most-recent publish date wins.

def test_published_overlay_with_recent_date_wins(monkeypatch):
    """Synthetic seam: Del Norte (older publish) vs Westview (newer)."""
    big_square = _make_square(-117.10, 33.03, 0.05)  # contains test point
    frame = _build_synthetic_frame([
        {
            "schnam": "Del Norte High",
            "ncessch": "1", "leaid": "0631290",
            "district_name": "Poway Unified",
            "level_name": "high",
            "published_date": "2023-06-15",
            "source": "published",
            "geometry": big_square,
        },
        {
            "schnam": "Westview High",
            "ncessch": "2", "leaid": "0631290",
            "district_name": "Poway Unified",
            "level_name": "high",
            "published_date": "2024-09-01",
            "source": "published",
            "geometry": big_square,
        },
    ])
    _patch_load_boundaries(monkeypatch, frame)
    from src.scoring.schools.boundary import assign_schools
    r = assign_schools(33.03, -117.10)
    assert r["high"].school_name == "Westview High"
    assert r["high"].confidence == "high"


# ---------------------------------------------------------------------------
# Rule 2: published overlay beats SABS legacy.

def test_published_overlay_beats_sabs(monkeypatch):
    """A Φ9 published overlay (newer + canonical) should win over a SABS row."""
    geom = _make_square(-117.30, 33.13, 0.05)
    frame = _build_synthetic_frame([
        {
            "schnam": "Carlsbad High",
            "ncessch": "1", "leaid": "0607500",
            "district_name": "Carlsbad Unified",
            "level_name": "high",
            "published_date": None,
            "source": "sabs",
            "geometry": geom,
        },
        {
            "schnam": "Sage Creek High",
            "ncessch": "2", "leaid": "0607500",
            "district_name": "Carlsbad Unified",
            "level_name": "high",
            "published_date": "2024-09-01",
            "source": "published",
            "geometry": geom,
        },
    ])
    _patch_load_boundaries(monkeypatch, frame)
    from src.scoring.schools.boundary import assign_schools
    r = assign_schools(33.13, -117.30)
    # Published overlay wins.
    assert r["high"].school_name == "Sage Creek High"


# ---------------------------------------------------------------------------
# Rule 3: smaller polygon wins (carve-out).

def test_smaller_carveout_wins_within_published_tier(monkeypatch):
    """Two published overlays at the same date — smaller polygon is the
    carve-out and wins."""
    big = _make_square(-117.20, 32.93, 0.10)
    small = _make_square(-117.20, 32.93, 0.02)
    frame = _build_synthetic_frame([
        {
            "schnam": "Torrey Pines High",
            "ncessch": "1", "leaid": "0633840",
            "district_name": "San Dieguito Union High",
            "level_name": "high",
            "published_date": "2024-09-01",
            "source": "published",
            "geometry": big,
        },
        {
            "schnam": "Canyon Crest Academy",
            "ncessch": "2", "leaid": "0633840",
            "district_name": "San Dieguito Union High",
            "level_name": "high",
            "published_date": "2024-09-01",
            "source": "published",
            "geometry": small,
        },
    ])
    _patch_load_boundaries(monkeypatch, frame)
    from src.scoring.schools.boundary import assign_schools
    r = assign_schools(32.93, -117.20)
    assert r["high"].school_name == "Canyon Crest Academy"


# ---------------------------------------------------------------------------
# Rule 3b: alphabetical tiebreak in real SABS-only data.

def test_sabs_duplicate_polygons_resolve_alphabetically(monkeypatch):
    """Real-data scenario: Carlsbad USD's SABS file has Carlsbad + Sage
    Creek polygons of identical size. Rule 3b (alphabetical) picks the
    first deterministically."""
    geom = _make_square(-117.30, 33.13, 0.05)
    frame = _build_synthetic_frame([
        {
            "schnam": "Sage Creek High",  # alphabetically second
            "ncessch": "1", "leaid": "0607500",
            "district_name": "Carlsbad Unified",
            "level_name": "high",
            "published_date": None,
            "source": "sabs",
            "geometry": geom,
        },
        {
            "schnam": "Carlsbad High",  # alphabetically first
            "ncessch": "2", "leaid": "0607500",
            "district_name": "Carlsbad Unified",
            "level_name": "high",
            "published_date": None,
            "source": "sabs",
            "geometry": geom,
        },
    ])
    _patch_load_boundaries(monkeypatch, frame)
    from src.scoring.schools.boundary import assign_schools
    r = assign_schools(33.13, -117.30)
    assert r["high"].school_name == "Carlsbad High"


# ---------------------------------------------------------------------------
# Behavior preserved when source/published_date columns are absent.

def test_legacy_sabs_only_frame_works_unchanged(monkeypatch):
    """When the frame lacks `source` and `published_date` columns (the
    pre-Φ9 layout), assign_schools defaults to source='sabs' and
    published_date=None — matching the legacy code path."""
    geom_big = _make_square(-117.20, 32.93, 0.10)
    geom_small = _make_square(-117.20, 32.93, 0.02)
    frame = _build_synthetic_frame([
        {
            "schnam": "Parent School",
            "ncessch": "1", "leaid": "X",
            "district_name": "D",
            "level_name": "high",
            "geometry": geom_big,
        },
        {
            "schnam": "Carveout School",
            "ncessch": "2", "leaid": "X",
            "district_name": "D",
            "level_name": "high",
            "geometry": geom_small,
        },
    ])
    _patch_load_boundaries(monkeypatch, frame)
    from src.scoring.schools.boundary import assign_schools
    r = assign_schools(32.93, -117.20)
    # Smaller polygon wins (rule 3).
    assert r["high"].school_name == "Carveout School"


# ---------------------------------------------------------------------------
# Single-overlay case (no resolution needed).

def test_single_overlay_no_resolution(monkeypatch):
    """The fast path: exactly one polygon covers the point."""
    geom = _make_square(-117.20, 32.93, 0.10)
    frame = _build_synthetic_frame([
        {
            "schnam": "Only School",
            "ncessch": "1", "leaid": "X",
            "district_name": "D",
            "level_name": "high",
            "geometry": geom,
        },
    ])
    _patch_load_boundaries(monkeypatch, frame)
    from src.scoring.schools.boundary import assign_schools
    r = assign_schools(32.93, -117.20)
    assert r["high"].school_name == "Only School"
    assert r["high"].confidence == "high"
