"""Boundary-based school assignment for San Diego County addresses.

Loads NCES SABS 2015-16 attendance-boundary polygons (filtered to SD
county districts via CDE pubschls cross-reference) and resolves a
lat/lon point to its assigned elementary/middle/high school per the
attendance zone the point falls within.

SABS 2015-16 is the most recent national attendance-boundary release
NCES has published (the program was experimental and discontinued).
Boundaries have drifted in fast-growing North County areas (Del Sur,
4S Ranch, parts of Carmel Valley) since 2015, so this is treated as a
floor of correctness — v4.1 Φ9 / J.1 layers published top-HS overlays
on top of SABS for the 22-school focus list, and Φ2 / B closes the
known SABS district gaps below via locator-grid reconstruction.

Known SABS data gaps (district missing entirely from the 2015-16 file):
- Bonsall Unified (borders Pine hills; small district)
- Lakewood Union ESD (east county, less relevant for the active user)
- National Elementary (South Bay, less relevant)
- Oakdale City Unified (NE county)
- Springfield Union HSD has only 3 of 5 schools represented

For any address that falls outside all covered polygons at a given level,
`assign_schools` returns confidence="uncovered" (None school_name).
`house.score_house` then routes uncovered levels through Φ14's
`infer_assigned_school` (nearest comprehensive non-charter school at
level), labeled confidence="low" — giving 100% SD-county coverage.
The legacy GreatSchools-derived path in `src/scoring/school_scorer.py`
only fires when SABS itself is missing from disk.

§J.1 overlay-conflict resolution fires when multiple polygons cover
the same point (e.g., post-Φ9 published-overlay vs SABS-legacy seam).
See `_resolve_multi_hit` and `src/scoring/schools/overlay_conflict.py`.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

import geopandas as gpd
from shapely.geometry import Point

logger = logging.getLogger(__name__)

Level = Literal["elementary", "middle", "high"]
_LEVELS: tuple[Level, ...] = ("elementary", "middle", "high")

# Default location for the extracted SD-county SABS file produced by the
# acquisition script. ~5 MB; loads in ~0.5s with pyogrio.
DEFAULT_GPKG = Path(".school_data_cache/boundary/sd_county_sabs.gpkg")


# ---------------------------------------------------------------------------
# Public types


class AssignedSchool:
    """A single attendance-boundary assignment result.

    `confidence` reflects how trustworthy the assignment is:
    - "high":   point fell inside a SABS polygon at this level.
    - "uncovered": no SABS polygon covers this point at this level
      (district not in SABS, or address outside known polygons).
    """

    __slots__ = ("level", "school_name", "ncessch", "leaid", "district_name", "confidence")

    def __init__(
        self,
        level: Level,
        school_name: str | None,
        ncessch: str | None,
        leaid: str | None,
        district_name: str | None,
        confidence: str,
    ) -> None:
        self.level = level
        self.school_name = school_name
        self.ncessch = ncessch
        self.leaid = leaid
        self.district_name = district_name
        self.confidence = confidence

    def __repr__(self) -> str:
        return (
            f"AssignedSchool({self.level}, {self.school_name!r}, "
            f"{self.district_name!r}, {self.confidence!r})"
        )

    def to_dict(self) -> dict:
        return {
            "level": self.level,
            "school_name": self.school_name,
            "ncessch": self.ncessch,
            "leaid": self.leaid,
            "district_name": self.district_name,
            "confidence": self.confidence,
        }


# ---------------------------------------------------------------------------
# Loading


@lru_cache(maxsize=1)
def _load_boundaries(gpkg_path: Path = DEFAULT_GPKG) -> gpd.GeoDataFrame:
    """Load SD county SABS boundaries from the extracted GeoPackage."""
    if not gpkg_path.exists():
        raise FileNotFoundError(
            f"SABS boundary file missing: {gpkg_path}. Regenerate via "
            f"`python scripts/extract_sd_county_sabs.py` (requires the "
            f"raw NCES SABS 2015-16 shapefile under "
            f".school_data_cache/boundary/SABS_1516/). See "
            f"docs/runbooks/school_data_annual_refresh.md §1.5 (SABS) "
            f"for the full annual-refresh procedure."
        )
    gdf = gpd.read_file(gpkg_path)
    # The acquisition script reprojects to WGS84 (EPSG:4326) so lat/lon
    # points can be used directly.
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(epsg=4326)
    # Drop rows with missing geometry entirely (defensive, ~0 in SD county).
    gdf = gdf[gdf.geometry.notna()].copy()
    # Repair self-intersecting rings via buffer(0). SD-county SABS has
    # 4 such polygons (Farb Middle / De Portola Middle / Serra High in
    # SDUSD's Tierrasanta-area shared self-intersection at
    # (32.8413, -117.0973), plus Feaster Charter in Chula Vista
    # Elementary). Pre-fix, the loader dropped these 4 polygons
    # entirely on the `is_valid` filter, so every address inside any
    # of them resolved as `uncovered` and fell through to Φ14
    # nearest-school inference at low confidence — silently
    # downgrading thousands of Tierrasanta-area SDUSD addresses that
    # are genuinely zoned to Serra High / Farb Middle / De Portola
    # Middle via SABS. buffer(0) is the standard shapely repair for
    # ring self-intersection (boost-geometry calls it "make-valid");
    # the resulting polygon contains exactly the same point set
    # modulo the degenerate intersection point, so spatial-index
    # queries return the same hits as the unrepaired version would
    # if shapely supported invalid polys in sindex.
    invalid_mask = ~gdf.geometry.is_valid
    if invalid_mask.any():
        n_invalid = int(invalid_mask.sum())
        gdf.loc[invalid_mask, "geometry"] = (
            gdf.loc[invalid_mask, "geometry"].buffer(0)
        )
        # Belt-and-suspenders: drop any rows where buffer(0) didn't
        # fully repair (e.g., truly malformed multi-polygons). In
        # SD-county data buffer(0) repairs all 4 invalid cases.
        still_invalid = ~gdf.geometry.is_valid
        if still_invalid.any():
            logger.warning(
                "boundary: buffer(0) didn't repair %d/%d invalid "
                "geometries — dropping those rows: %s",
                int(still_invalid.sum()), n_invalid,
                gdf.loc[still_invalid, "schnam"].tolist(),
            )
            gdf = gdf[~still_invalid].copy()
        else:
            logger.debug(
                "boundary: repaired %d invalid geometries via buffer(0)",
                n_invalid,
            )
    logger.debug(
        f"Loaded {len(gdf)} SABS boundary polygons from {gpkg_path}"
    )
    return gdf


_PER_LEVEL_ATTR = "_school_per_level_subsets"


def _per_level_index(
    gdf: gpd.GeoDataFrame, level: Level
) -> gpd.GeoDataFrame:
    """Subset of SABS polygons for one school level, with spatial index ready.

    The per-level subsets are cached directly on the parent gdf via
    `gdf.attrs` so the cache lifetime is tied to the gdf object's
    lifetime — when `_load_boundaries.cache_clear()` runs (e.g. in
    test setup) the next gdf is fresh and uncached. Without this
    binding, a process-level dict keyed by `id(gdf)` could return
    stale subsets to a new gdf whose Python id happens to match a
    GC'd predecessor's, breaking the boundary-overlay test fixtures
    that monkeypatch _load_boundaries between tests.

    Profile-driven optimization: assign_schools was 53% of score_house
    runtime pre-cache; per-level slicing was the dominant cost inside.
    """
    cache: dict[Level, gpd.GeoDataFrame] | None = gdf.attrs.get(_PER_LEVEL_ATTR)
    if cache is not None and level in cache:
        return cache[level]
    sub = gdf[gdf["level_name"] == level]
    if cache is None:
        cache = {}
        gdf.attrs[_PER_LEVEL_ATTR] = cache
    cache[level] = sub
    return sub


# ---------------------------------------------------------------------------
# Assignment


def assign_schools(
    lat: float,
    lon: float,
    gpkg_path: Path = DEFAULT_GPKG,
) -> dict[Level, AssignedSchool]:
    """Resolve an address (lat/lon) to its assigned (E, M, H) schools.

    Returns a dict keyed by level; every level is present in the result
    with one of three `confidence` values:

    - "high": point fell inside exactly one SABS polygon at this level,
      or multiple polygons resolved cleanly via the §J.1 overlay-
      conflict rules in `_resolve_multi_hit`.
    - "uncovered": no SABS polygon covers this point at this level
      (district not in SABS, or address outside known polygons). The
      caller (typically `house.score_house`) routes uncovered levels
      through `infer_assigned_school` for the Φ14 nearest-school
      fallback.
    - "ambiguous": multiple overlapping SABS/overlay polygons covered
      the point and the §J.1 4-step resolution rule couldn't pick a
      unique winner. `school_name` is None in this case; the listing
      surfaces as ambiguous in the house-level confidence rollup so
      the operator can triage manually.

    Args:
        lat: WGS84 latitude (degrees north).
        lon: WGS84 longitude (degrees east — negative in California).
        gpkg_path: override the default SABS GeoPackage location.

    Returns:
        dict {level → AssignedSchool}.
    """
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise ValueError(f"lat/lon out of range: ({lat}, {lon})")

    gdf = _load_boundaries(gpkg_path)
    point = Point(lon, lat)

    out: dict[Level, AssignedSchool] = {}
    for level in _LEVELS:
        sub = _per_level_index(gdf, level)
        # Use the spatial index directly for fast point-in-polygon
        # lookup. `sub.sindex.query(point, predicate='intersects')`
        # returns row positions without materializing a new GeoDataFrame;
        # pre-this-optimization the equivalent `sub[sub.contains(point)]`
        # path triggered a pandas deepcopy of the filtered frame on every
        # call (~0.7ms per level → 2.1ms per score_house call). The
        # sindex path is ~25x faster (0.03ms per level).
        #
        # `predicate='intersects'` is used instead of `'contains'` because
        # `'contains'` returns 0 hits on our SABS data (likely a
        # shapely/geopandas boundary-handling quirk on point predicates).
        # For a point and a polygon, intersects ≡ polygon-contains-point
        # ≡ point-within-polygon — verified equal-cardinality against
        # the old `sub.contains(point)` path for Carmel Valley + every
        # other sentinel address. Multi-hit resolution still materializes
        # the (small) hits frame for the §J.1 4-step rule.
        hit_positions = sub.sindex.query(point, predicate="intersects")
        n_hits = len(hit_positions)
        if n_hits == 0:
            out[level] = AssignedSchool(level, None, None, None, None, "uncovered")
            continue
        # §J.1 v4.1 — multi-hit resolution via the 4-step rule.
        # For SABS-only data every candidate carries source='sabs' +
        # published_date=None, so the rule degenerates to "smaller
        # polygon wins" (rule 3) — matching the pre-Φ9 inline behavior.
        # When Φ9 lands top-HS overlays with source='published' +
        # published_date set, rules 1 and 2 fire first and the function
        # returns the right winner with no further plumbing churn.
        if n_hits > 1:
            hits = sub.iloc[hit_positions]
            row = _resolve_multi_hit(hits, level)
            if row is None:
                # The §J.1 rule didn't produce a unique winner —
                # surface as ambiguous-confidence with no school
                # name. Manual triage queue picks it up. Preserve
                # the district name when all conflicting polygons
                # share one (which is always the case in SD-county
                # SABS today — verified by audit: 0 cross-district
                # multi-hits across a 100-point sample). Without
                # district preservation, score_house can't enumerate
                # T2 options for ambiguous addresses, silently
                # dropping the in-district lottery layer for what's
                # otherwise a perfectly enumerable district.
                hit_districts = set(
                    d for d in hits["district_name"].dropna().unique()
                )
                ambig_district = (
                    next(iter(hit_districts)) if len(hit_districts) == 1 else None
                )
                out[level] = AssignedSchool(
                    level, None, None, None, ambig_district, "ambiguous",
                )
                continue
        else:
            row = sub.iloc[hit_positions[0]]
        schnam = row.get("schnam")
        # SABS uses "Unassigned" (with ncessch sentinels 99991/99993) as a
        # placeholder for areas inside a district that aren't zoned to any
        # specific school — commercial zones, parks, undeveloped regions.
        # 22 such polygons exist in SD county. Pre-fix, score_house
        # returned `school_name="Unassigned"` with confidence="high",
        # which downstream consumers (audit logs, sheet output) showed
        # to the user as if "Unassigned" were a real school name. Treat
        # these as uncovered so the Φ14 nearest-school inference fills
        # in a real neighbor school at low confidence — the right
        # downstream behavior since the address has no zoned school.
        # Preserve district_name so the access_set still enumerates
        # in-district T2 options (consistent with the ambiguous-multi-hit
        # district-preservation path: the address IS geographically
        # inside a district, even if its specific school assignment is
        # absent).
        if schnam == "Unassigned":
            out[level] = AssignedSchool(
                level, None, None, None,
                row.get("district_name") or None,
                "uncovered",
            )
            continue
        out[level] = AssignedSchool(
            level=level,
            school_name=schnam,
            ncessch=row.get("ncessch"),
            leaid=row.get("leaid"),
            district_name=row.get("district_name"),
            confidence="high",
        )
    return out


def _resolve_multi_hit(hits, level: Level):
    """Apply §J.1 v4.1 conflict resolution to multiple polygons covering
    the same point. Returns the winning row or None when ambiguous.

    The geopandas frame must carry the geometry column (used for area
    computation in rule 3); `source` and `published_date` columns are
    optional — defaults are `'sabs'` and None (matching legacy SABS
    data) when the frame doesn't carry them.
    """
    from src.scoring.schools.overlay_conflict import (
        OverlayCandidate,
        resolve_overlay_conflict,
    )

    # Equal-area projection for valid area comparisons in CA.
    areas = hits.geometry.to_crs(epsg=3310).area
    candidates: list[OverlayCandidate] = []
    for idx, row in hits.iterrows():
        # `source` and `published_date` are optional columns added by
        # Φ9 overlay-merge code; default to SABS legacy values when
        # absent so SABS-only callers continue working unchanged.
        src = row.get("source") if "source" in hits.columns else "sabs"
        pdate = row.get("published_date") if "published_date" in hits.columns else None
        candidates.append(OverlayCandidate(
            school_name=row.get("schnam") or "",
            published_date=pdate,
            source=(src or "sabs"),
            area_sqm=float(areas.loc[idx]),
        ))
    result = resolve_overlay_conflict(candidates)
    if result.winner is None:
        return None
    # Find the winning row by matching school_name + area back to the
    # original frame. Multiple rows could share a school_name if SABS
    # has parent+carveout for the same school — pick the row matching
    # the winner's area.
    for idx, row in hits.iterrows():
        if (row.get("schnam") or "") != result.winner.school_name:
            continue
        if abs(float(areas.loc[idx]) - result.winner.area_sqm) < 1.0:
            return row
    # Fallback: any row matching the winner's school name.
    matching = hits[hits["schnam"] == result.winner.school_name]
    if len(matching) > 0:
        return matching.iloc[0]
    return None


def coverage_summary(gpkg_path: Path = DEFAULT_GPKG) -> dict[str, dict[str, int]]:
    """Per-district SABS coverage counts {district: {level: n}}.

    Useful for diagnostics and for the validation harness.
    """
    gdf = _load_boundaries(gpkg_path)
    out: dict[str, dict[str, int]] = {}
    for district, sub in gdf.groupby("district_name"):
        out[district] = sub["level_name"].value_counts().to_dict()
    return out
