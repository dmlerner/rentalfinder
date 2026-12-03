"""Cache freshness check results to avoid repeated HTTP requests."""

import json
import logging
from datetime import timedelta
from pathlib import Path

from src.cache.base import BaseJsonCache

logger = logging.getLogger(__name__)


class FreshnessCache(BaseJsonCache):
    """Cache freshness check results with TTL.

    Avoids making repeated HTTP requests to check if Craigslist
    listings are still active. Results are cached to disk with a
    configurable TTL.
    """

    def __init__(self, cache_dir: str | Path = ".freshness_cache", ttl_hours: int = 24):
        super().__init__(cache_dir=cache_dir, ttl=timedelta(hours=ttl_hours))

    def _make_cache_key(self, raw_key: str) -> str:
        """Generate a safe filename from listing_id.

        For simple IDs, use them directly. For URLs or complex strings,
        hash them.
        """
        safe_chars = set(
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
        )
        if all(c in safe_chars for c in raw_key) and len(raw_key) < 100:
            return raw_key
        return super()._make_cache_key(raw_key)

    def set(self, listing_id: str, is_fresh: bool) -> None:
        """Cache a freshness result."""
        hashed = self._make_cache_key(listing_id)
        path = self._cache_path(hashed)
        self._write(path, {"listing_id": listing_id, "is_fresh": is_fresh})

    def get(self, listing_id: str) -> bool | None:
        """Get cached freshness result.

        Returns:
            True if fresh, False if expired, None if not cached or cache expired
        """
        hashed = self._make_cache_key(listing_id)
        path = self._cache_path(hashed)
        # Try new format first
        result = self._read(path)
        if result is not None:
            return result.get("is_fresh")
        # Fall back to old format (is_fresh at root level)
        if path.exists():
            try:
                with open(path) as f:
                    data = json.load(f)
                if self._is_expired(data.get("cached_at", "")):
                    path.unlink(missing_ok=True)
                    return None
                return data.get("is_fresh")
            except (json.JSONDecodeError, KeyError):
                path.unlink(missing_ok=True)
        return None

    def needs_check(self, listing_id: str) -> bool:
        """Check if a listing needs a freshness check."""
        return self.get(listing_id) is None

    def clear_expired(self) -> int:
        """Remove expired cache entries."""
        removed = 0
        for cache_file in self.cache_dir.glob("*.json"):
            try:
                with open(cache_file) as f:
                    data = json.load(f)
                cached_at = data.get("cached_at", "")
                if self._is_expired(cached_at):
                    cache_file.unlink()
                    removed += 1
            except (json.JSONDecodeError, KeyError):
                cache_file.unlink()
                removed += 1
        return removed

    def get_stats(self) -> dict:
        """Get cache statistics."""
        total = 0
        fresh_count = 0
        expired_count = 0

        for cache_file in self.cache_dir.glob("*.json"):
            try:
                with open(cache_file) as f:
                    data = json.load(f)
                cached_at = data.get("cached_at", "")
                if self._is_expired(cached_at):
                    continue
                total += 1
                # Check both new format (data.is_fresh) and old format (root is_fresh)
                payload = data.get("data", data)
                if payload.get("is_fresh"):
                    fresh_count += 1
                else:
                    expired_count += 1
            except (json.JSONDecodeError, KeyError):
                continue

        return {
            "total": total,
            "fresh_count": fresh_count,
            "expired_count": expired_count,
        }
