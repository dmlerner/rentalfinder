"""Cache for Google Maps Distance Matrix API results."""

import json
import logging
from pathlib import Path

from src.cache.base import BaseJsonCache

logger = logging.getLogger(__name__)


class DistanceCache(BaseJsonCache):
    """Cache for distance matrix API results. No TTL (permanent)."""

    def __init__(self, cache_dir: str | Path = ".distance_cache"):
        super().__init__(cache_dir=cache_dir, ttl=None)
        self.hits = 0
        self.misses = 0

    def _route_key(
        self, origin_lat: float, origin_lon: float, dest_lat: float, dest_lon: float
    ) -> str:
        return f"{origin_lat:.6f},{origin_lon:.6f}|{dest_lat:.6f},{dest_lon:.6f}"

    def get(
        self, origin_lat: float, origin_lon: float, dest_lat: float, dest_lon: float
    ) -> dict | None:
        raw_key = self._route_key(origin_lat, origin_lon, dest_lat, dest_lon)
        hashed = self._make_cache_key(raw_key)
        path = self._cache_path(hashed)
        # Try new format first (via base class)
        result = self._read(path)
        if result is None and path.exists():
            # Fall back to old format (result stored directly, no wrapper)
            try:
                with open(path) as f:
                    result = json.load(f)
            except (json.JSONDecodeError, OSError):
                path.unlink(missing_ok=True)
                result = None
        if result is not None:
            self.hits += 1
        else:
            self.misses += 1
        return result

    def set(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        result: dict,
    ):
        raw_key = self._route_key(origin_lat, origin_lon, dest_lat, dest_lon)
        hashed = self._make_cache_key(raw_key)
        self._write(self._cache_path(hashed), result)

    def get_stats(self) -> dict:
        stats = super().get_stats()
        total = self.hits + self.misses
        stats.update({
            "hits": self.hits,
            "misses": self.misses,
            "total_requests": total,
            "hit_rate": (self.hits / total * 100) if total > 0 else 0,
        })
        return stats

    def clear(self) -> int:
        count = super().clear()
        self.hits = 0
        self.misses = 0
        return count
