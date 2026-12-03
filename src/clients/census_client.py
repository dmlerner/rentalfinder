"""Census Bureau client for demographics lookups using local shapefiles."""

import csv
import logging
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point

from src.cache.census_cache import CensusCache

logger = logging.getLogger(__name__)


class CensusClient:
    """Client for Census demographics lookups.

    Uses local TIGER/Line shapefiles for point-in-polygon tract lookups
    and pre-downloaded demographics CSV for tract-level data.
    No API calls required.
    """

    def __init__(
        self,
        demographics_csv: str | Path = "data/census/san_diego_demographics.csv",
        shapefile: str | Path = "data/census/shapefiles/tl_2023_06_tract.shp",
        cache_dir: str | Path = ".cache/census",
    ):
        """Initialize Census client.

        Args:
            demographics_csv: Path to demographics CSV file
            shapefile: Path to TIGER/Line tract shapefile
            cache_dir: Directory for caching coordinate lookups
        """
        self.demographics_csv = Path(demographics_csv)
        self.shapefile = Path(shapefile)
        self.cache = CensusCache(cache_dir)
        self._demographics: dict[str, dict] = {}
        self._tracts_gdf: gpd.GeoDataFrame | None = None
        self._load_demographics()
        self._load_shapefile()

    def _load_demographics(self) -> None:
        """Load demographics CSV into memory lookup table."""
        if not self.demographics_csv.exists():
            logger.warning(f"Demographics CSV not found: {self.demographics_csv}")
            return

        with open(self.demographics_csv) as f:
            reader = csv.DictReader(f)
            for row in reader:
                geoid = row["geoid"]
                self._demographics[geoid] = {
                    "name": row["name"],
                    "total_pop": int(row["total_pop"]),
                    "white_pct": float(row["white_pct"]),
                    "black_pct": float(row["black_pct"]),
                    "asian_pct": float(row["asian_pct"]),
                    "hispanic_pct": float(row["hispanic_pct"]),
                }
        logger.info(f"Loaded {len(self._demographics)} tract demographics")

    def _load_shapefile(self) -> None:
        """Load census tract shapefile into memory."""
        if not self.shapefile.exists():
            logger.warning(f"Shapefile not found: {self.shapefile}")
            return

        self._tracts_gdf = gpd.read_file(self.shapefile)
        # Build spatial index for fast lookups
        self._tracts_gdf.sindex
        logger.info(f"Loaded {len(self._tracts_gdf)} tract boundaries from shapefile")

    def get_tract_from_coordinates(self, lat: float, lon: float) -> str | None:
        """Get census tract GEOID for coordinates using local shapefile.

        Args:
            lat: Latitude
            lon: Longitude

        Returns:
            Census tract GEOID or None if lookup fails
        """
        cached = self.cache.get(lat, lon)
        if cached:
            return cached

        if self._tracts_gdf is None:
            logger.error("Shapefile not loaded, cannot lookup tract")
            return None

        point = Point(lon, lat)  # shapely uses (x, y) = (lon, lat)

        # Use spatial index for fast candidate lookup
        possible_matches_idx = list(self._tracts_gdf.sindex.intersection(point.bounds))
        if not possible_matches_idx:
            logger.warning(f"No tract found for ({lat}, {lon})")
            return None

        possible_matches = self._tracts_gdf.iloc[possible_matches_idx]
        matches = possible_matches[possible_matches.contains(point)]

        if len(matches) > 0:
            geoid = matches.iloc[0]["GEOID"]
            self.cache.set(lat, lon, geoid)
            return geoid

        logger.warning(f"No tract found for ({lat}, {lon})")
        return None

    def get_demographics_by_tract(self, tract_geoid: str) -> dict | None:
        """Get demographics for a census tract.

        Args:
            tract_geoid: Census tract GEOID (e.g., "06073010100")

        Returns:
            Dict with demographics data or None if tract not found
        """
        return self._demographics.get(tract_geoid)

    def get_demographics(self, lat: float, lon: float) -> dict | None:
        """Get demographics for coordinates (combines geocoding and lookup).

        This is the main entry point. It:
        1. Converts lat/lon to census tract GEOID (with caching)
        2. Looks up demographics for that tract

        Args:
            lat: Latitude
            lon: Longitude

        Returns:
            Dict with demographics data or None if lookup fails
        """
        tract_geoid = self.get_tract_from_coordinates(lat, lon)
        if not tract_geoid:
            return None
        return self.get_demographics_by_tract(tract_geoid)
