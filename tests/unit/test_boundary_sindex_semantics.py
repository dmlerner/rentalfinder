"""Pin: assign_schools' sindex.query path matches the old .contains() path.

Commit 1c1001c replaced `sub[sub.contains(point)]` with
`sub.sindex.query(point, predicate='intersects')` for a ~43%
speedup on the hot path. This test pins the equivalence so the
sindex path's predicate choice (intersects vs contains) doesn't
silently change behavior across future geopandas / shapely upgrades.

Background: in the geopandas version we ship against,
`predicate='contains'` returns 0 hits for point queries on the SABS
polygons (likely a shapely-prepared-geometry quirk on point
predicates), while `predicate='intersects'` returns the same hits
as the old `.contains(point)` boolean-indexing path. For a point
and a polygon, intersects ≡ polygon-contains-point ≡ point-within-
polygon, so the choice is safe — but it's worth pinning to catch a
future shapely behavior change.
"""
from __future__ import annotations

from pathlib import Path

import pytest


def _have_sabs():
    return Path(".school_data_cache/boundary/sd_county_sabs.gpkg").exists()


pytestmark = pytest.mark.skipif(
    not _have_sabs(),
    reason="SABS GeoPackage not on disk",
)


@pytest.fixture(scope="module")
def boundary_data():
    from src.scoring.schools.boundary import _load_boundaries, _per_level_index
    gdf = _load_boundaries()
    return gdf, _per_level_index


# A handful of sentinel addresses across the focus-list HS zones.
# Each must produce the SAME set of hits from the sindex 'intersects'
# query and the legacy `.contains()` boolean-index path.
_SENTINELS = [
    # (label, lat, lon)
    ("carmel_valley", 32.9281, -117.19765),     # Torrey Pines zone
    ("4s_ranch", 33.03445, -117.10952),         # Del Norte zone
    ("rancho_bernardo", 33.013, -117.060),      # RB HS zone
    ("la_jolla", 32.8478, -117.2742),           # La Jolla HS zone
    ("pine_hills", 39.29, -105.10),         # Bonsall (uncovered)
]


@pytest.mark.parametrize("label,lat,lon", _SENTINELS)
def test_sindex_intersects_matches_contains(boundary_data, label, lat, lon):
    """For each sentinel, sindex.query(predicate='intersects') returns the
    same set of row positions as the old `sub[sub.contains(point)]` path."""
    from shapely.geometry import Point
    gdf, _per_level_index = boundary_data
    point = Point(lon, lat)
    for level in ("elementary", "middle", "high"):
        sub = _per_level_index(gdf, level)
        # Legacy path
        contains_mask = sub.contains(point)
        legacy_positions = set(contains_mask.values.nonzero()[0].tolist())
        # New path
        sindex_positions = set(
            int(i) for i in sub.sindex.query(point, predicate="intersects")
        )
        assert legacy_positions == sindex_positions, (
            f"{label} @ ({lat}, {lon}) at level={level}: "
            f"legacy contains() found {legacy_positions} but "
            f"sindex.query(intersects) found {sindex_positions}. "
            f"If the predicate semantics changed in a geopandas/shapely "
            f"upgrade, switch back to 'contains' or to whatever predicate "
            f"matches the legacy result."
        )


def test_sindex_contains_predicate_is_currently_empty(boundary_data):
    """Document the geopandas quirk that motivated using 'intersects'
    instead of 'contains'. If a future geopandas upgrade fixes this,
    this test fails — and the code comment in boundary.py becomes
    incorrect, prompting a switch back to 'contains' for clarity."""
    from shapely.geometry import Point
    gdf, _per_level_index = boundary_data
    # Use Carmel Valley — known to be inside the Torrey Pines HS zone
    point = Point(-117.19765, 32.9281)
    sub = _per_level_index(gdf, "high")
    contains_results = list(sub.sindex.query(point, predicate="contains"))
    # If this assertion fails, geopandas' sindex.query semantics changed.
    # Investigate and either:
    #   (a) Switch boundary.py back to predicate='contains' (cleaner naming)
    #   (b) Update this docstring + assertion to reflect the new behavior
    assert contains_results == [], (
        f"geopandas sindex.query(point, predicate='contains') now returns "
        f"{contains_results} (was [] when boundary.py's intersects-choice "
        f"was made). Investigate switching back to 'contains'."
    )
