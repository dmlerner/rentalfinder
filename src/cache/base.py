"""Base class for JSON file-based caches."""

import hashlib
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class BaseJsonCache:
    """Base class for file-based JSON caches.

    Provides common infrastructure: directory management, hashed keys,
    JSON serialization, TTL expiration, stats, and clearing.

    Subclasses typically override get/set with domain-specific signatures
    that build a raw_key string and call _read/_write.
    """

    def __init__(
        self,
        cache_dir: str | Path,
        ttl: timedelta | None = None,
    ):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ttl = ttl

    def _make_cache_key(self, raw_key: str) -> str:
        """Hash a raw key string into an md5 hex digest."""
        return hashlib.md5(raw_key.encode()).hexdigest()

    def _cache_path(self, hashed_key: str) -> Path:
        """Get file path for a hashed cache key."""
        return self.cache_dir / f"{hashed_key}.json"

    def _is_expired(self, cached_at: str) -> bool:
        """Check if a cached_at timestamp is expired per this cache's TTL."""
        if self.ttl is None:
            return False
        if not cached_at:
            return True
        try:
            cached_time = datetime.fromisoformat(cached_at)
            return datetime.now() - cached_time > self.ttl
        except ValueError:
            return True

    def _read(self, path: Path) -> dict | None:
        """Read and validate a cache file. Returns the 'data' payload or None."""
        if not path.exists():
            return None
        try:
            with open(path) as f:
                cached = json.load(f)
            if self._is_expired(cached.get("cached_at", "")):
                path.unlink(missing_ok=True)
                return None
            return cached.get("data")
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            logger.warning(f"Invalid cache file {path}: {e}")
            path.unlink(missing_ok=True)
            return None

    def _write(self, path: Path, data: Any) -> None:
        """Write data to a cache file with timestamp."""
        cached = {
            "data": data,
            "cached_at": datetime.now().isoformat(),
        }
        try:
            with open(path, "w") as f:
                json.dump(cached, f, indent=2)
        except OSError as e:
            logger.error(f"Failed to write cache {path}: {e}")

    def get(self, raw_key: str) -> Any | None:
        """Get cached data by raw key string."""
        hashed = self._make_cache_key(raw_key)
        return self._read(self._cache_path(hashed))

    def set(self, raw_key: str, data: Any) -> None:
        """Cache data by raw key string."""
        hashed = self._make_cache_key(raw_key)
        self._write(self._cache_path(hashed), data)

    def clear(self) -> int:
        """Delete all cache files. Returns count deleted."""
        count = 0
        for f in self.cache_dir.glob("*.json"):
            f.unlink()
            count += 1
        return count

    def get_stats(self) -> dict:
        """Get cache statistics."""
        cache_files = list(self.cache_dir.glob("*.json"))
        total_size = sum(f.stat().st_size for f in cache_files)
        return {
            "cache_dir": str(self.cache_dir),
            "total_entries": len(cache_files),
            "total_size_mb": round(total_size / 1024 / 1024, 2),
        }
