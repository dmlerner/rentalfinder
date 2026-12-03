"""Simple file-based cache for apartment listings pages."""

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from src.cache.base import BaseJsonCache


class PageCache(BaseJsonCache):
    """Cache HTML pages to disk to avoid re-scraping."""

    def __init__(
        self,
        cache_dir: str = ".cache",
        ttl_hours: float = 24,
        detail_ttl_hours: float = 168,  # 7 days for detail pages
        max_size_mb: int = 500,
    ):
        # No TTL on get - cache is permanent; TTL only used by clear_expired
        super().__init__(cache_dir=cache_dir, ttl=None)
        self.list_ttl = timedelta(hours=ttl_hours)
        self.detail_ttl = timedelta(hours=detail_ttl_hours)
        self.max_size_bytes = max_size_mb * 1024 * 1024

    def _is_detail_page(self, url: str) -> bool:
        """Check if URL is a detail page (vs search results page)."""
        return bool(re.search(r"/[a-z0-9]{7,}/?\??", url))

    def _get_ttl(self, url: str) -> timedelta:
        """Get appropriate TTL based on URL type."""
        return self.detail_ttl if self._is_detail_page(url) else self.list_ttl

    def get(self, url: str) -> str | None:
        """Get cached page content. No expiration check - cache is permanent."""
        hashed = self._make_cache_key(url)
        path = self._cache_path(hashed)
        if not path.exists():
            return None
        try:
            with open(path) as f:
                data = json.load(f)
            # Support both new format (data.content) and old format (root content)
            payload = data.get("data", data)
            return payload.get("content") if isinstance(payload, dict) else None
        except (json.JSONDecodeError, KeyError, ValueError):
            path.unlink(missing_ok=True)
            return None

    def set(self, url: str, content: str):
        """Cache page content."""
        hashed = self._make_cache_key(url)
        path = self._cache_path(hashed)
        self._write(path, {"url": url, "content": content})

    def _get_cache_size(self) -> int:
        """Get total size of cache directory in bytes."""
        total_size = 0
        for cache_file in self.cache_dir.glob("*.json"):
            try:
                total_size += cache_file.stat().st_size
            except OSError:
                pass
        return total_size

    def _enforce_size_limit(self):
        """Remove oldest cache files if cache exceeds size limit."""
        current_size = self._get_cache_size()
        if current_size <= self.max_size_bytes:
            return
        cache_files = []
        for cache_file in self.cache_dir.glob("*.json"):
            try:
                mtime = cache_file.stat().st_mtime
                size = cache_file.stat().st_size
                cache_files.append((mtime, size, cache_file))
            except OSError:
                continue
        cache_files.sort()
        for mtime, size, cache_file in cache_files:
            if current_size <= self.max_size_bytes * 0.8:
                break
            try:
                cache_file.unlink()
                current_size -= size
            except OSError:
                pass

    def clear(self):
        """Clear all cached pages."""
        for cache_file in self.cache_dir.glob("*.json"):
            cache_file.unlink()

    def clear_expired(self):
        """Remove expired cache entries."""
        for cache_file in self.cache_dir.glob("*.json"):
            try:
                with open(cache_file) as f:
                    data = json.load(f)
                # Support both formats
                payload = data.get("data", data)
                url = payload.get("url", "") if isinstance(payload, dict) else ""
                ttl = self._get_ttl(url)
                cached_at_str = data.get("cached_at", "")
                cached_at = datetime.fromisoformat(cached_at_str)
                if datetime.now() - cached_at > ttl:
                    cache_file.unlink()
            except (json.JSONDecodeError, KeyError, ValueError):
                cache_file.unlink()

    def get_stats(self) -> dict:
        """Get cache statistics broken down by type."""
        cache_files = list(self.cache_dir.glob("*.json"))
        total = len(cache_files)
        total_size = 0

        list_pages = {"count": 0, "expired": 0}
        detail_pages = {"count": 0, "expired": 0}

        for cache_file in cache_files:
            try:
                file_size = cache_file.stat().st_size
                total_size += file_size

                with open(cache_file) as f:
                    data = json.load(f)

                # Support both formats
                payload = data.get("data", data)
                url = payload.get("url", "") if isinstance(payload, dict) else ""
                is_detail = self._is_detail_page(url)
                ttl = self._get_ttl(url)
                cached_at = datetime.fromisoformat(data["cached_at"])
                is_expired = datetime.now() - cached_at > ttl

                if is_detail:
                    detail_pages["count"] += 1
                    if is_expired:
                        detail_pages["expired"] += 1
                else:
                    list_pages["count"] += 1
                    if is_expired:
                        list_pages["expired"] += 1
            except Exception:
                list_pages["expired"] += 1

        total_expired = list_pages["expired"] + detail_pages["expired"]

        return {
            "total": total,
            "valid": total - total_expired,
            "expired": total_expired,
            "list_pages": list_pages["count"],
            "list_pages_valid": list_pages["count"] - list_pages["expired"],
            "detail_pages": detail_pages["count"],
            "detail_pages_valid": detail_pages["count"] - detail_pages["expired"],
            "list_ttl_hours": self.list_ttl.total_seconds() / 3600,
            "detail_ttl_hours": self.detail_ttl.total_seconds() / 3600,
            "size_mb": total_size / (1024 * 1024),
            "max_size_mb": self.max_size_bytes / (1024 * 1024),
        }
