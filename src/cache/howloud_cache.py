"""Cache implementation for HowLoud API noise score responses."""

import logging
from pathlib import Path

from src.cache.base import BaseJsonCache

logger = logging.getLogger(__name__)


class HowLoudCache(BaseJsonCache):
    """File-based cache for HowLoud API responses.

    Stores noise scores by coordinate hash (lat/lon). Cache is permanent
    since noise levels don't change frequently.
    """

    def __init__(
        self,
        cache_dir: str | Path = ".howloud_cache",
        ttl_days: int = 365,
        max_size_mb: int = 100,
    ):
        # No TTL expiration on get - cache is permanent
        super().__init__(cache_dir=cache_dir, ttl=None)
        self.max_size_bytes = max_size_mb * 1024 * 1024

    def _coord_key(self, lat: float, lon: float) -> str:
        """Build raw key from coordinates (6 decimal places)."""
        return f"{lat:.6f},{lon:.6f}"

    def get(self, lat: float, lon: float) -> dict | None:
        """Get cached noise score for coordinates."""
        raw_key = self._coord_key(lat, lon)
        hashed = self._make_cache_key(raw_key)
        result = self._read(self._cache_path(hashed))
        if result is not None:
            logger.debug(f"Cache hit for ({lat:.6f}, {lon:.6f})")
        return result

    def set(self, lat: float, lon: float, data: dict) -> None:
        """Cache noise score for coordinates."""
        raw_key = self._coord_key(lat, lon)
        hashed = self._make_cache_key(raw_key)
        self._write(self._cache_path(hashed), data)
        logger.debug(f"Cached result for ({lat:.6f}, {lon:.6f})")

    def get_stats(self) -> dict:
        """Get cache statistics."""
        stats = super().get_stats()
        stats["max_size_mb"] = self.max_size_bytes / 1024 / 1024
        return stats

    def clear(self) -> int:
        """Clear all cache entries."""
        count = super().clear()
        logger.info(f"Cleared {count} cache entries")
        return count
