"""Cache for Census tract lookups (coordinates -> tract GEOID)."""

import json
import logging
from pathlib import Path

from src.cache.base import BaseJsonCache

logger = logging.getLogger(__name__)


class CensusCache(BaseJsonCache):
    """File-based cache for Census tract lookups.

    Caches coordinate-to-tract mappings to avoid repeated Census API calls.
    Since tract boundaries don't change frequently, cached data is permanent.
    """

    def __init__(self, cache_dir: str | Path = ".census_cache"):
        super().__init__(cache_dir=cache_dir, ttl=None)

    def _coord_key(self, lat: float, lon: float) -> str:
        """Build raw key from coordinates (4 decimal places for tract-level)."""
        return f"{lat:.4f},{lon:.4f}"

    def get(self, lat: float, lon: float) -> str | None:
        """Get cached tract GEOID for coordinates."""
        raw_key = self._coord_key(lat, lon)
        hashed = self._make_cache_key(raw_key)
        path = self._cache_path(hashed)
        # Try new format first (data wrapper)
        result = self._read(path)
        if result is not None:
            logger.debug(f"Cache hit for ({lat:.4f}, {lon:.4f})")
            return result
        # Fall back to old format (tract_geoid at root)
        if path.exists():
            try:
                with open(path) as f:
                    cached = json.load(f)
                geoid = cached.get("tract_geoid")
                if geoid is not None:
                    logger.debug(f"Cache hit for ({lat:.4f}, {lon:.4f})")
                    return geoid
            except (json.JSONDecodeError, KeyError):
                path.unlink(missing_ok=True)
        return None

    def set(self, lat: float, lon: float, tract_geoid: str) -> None:
        """Cache tract GEOID for coordinates."""
        raw_key = self._coord_key(lat, lon)
        hashed = self._make_cache_key(raw_key)
        self._write(self._cache_path(hashed), tract_geoid)
        logger.debug(f"Cached tract {tract_geoid} for ({lat:.4f}, {lon:.4f})")

    def clear(self) -> int:
        count = super().clear()
        logger.info(f"Cleared {count} census cache entries")
        return count
