"""Cache for Apify scraper results to minimize API costs."""

import json
from datetime import timedelta
from pathlib import Path

from src.cache.base import BaseJsonCache


class ApifyCache:
    """Cache Apify results to avoid redundant actor runs.

    Two levels of caching via composition:
    - Search results: cached by (source, location) to avoid re-running searches
    - Individual listings: cached by (source, listing_id) for detail data
    """

    def __init__(
        self,
        cache_dir: Path | str = ".apify_cache",
        ttl_days: int | None = None,
    ):
        """Set up the two-level Apify result cache.

        ``ttl_days`` defaults to ``None`` (infinite). Apify charges per detail
        fetched (~$0.003/listing); the listings cache is the line item that
        controls whether a re-run pays again for data we already have. We
        keep entries forever by default — invalidate by deleting the cache
        dir if a refresh is wanted. To re-introduce expiration pass an int.
        """
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)
        ttl = timedelta(days=ttl_days) if ttl_days is not None else None
        self._searches = BaseJsonCache(self.cache_dir / "searches", ttl=ttl)
        self._listings = BaseJsonCache(self.cache_dir / "listings", ttl=ttl)

    def _hash_key(self, *parts: str) -> str:
        """Generate cache key from parts."""
        raw = "|".join(str(p).lower() for p in parts)
        return self._searches._make_cache_key(raw)

    @staticmethod
    def _resolve_mode(listing_mode: str | None) -> str:
        return listing_mode or "rent"

    def _search_keys(self, source: str, location: str, listing_mode: str) -> tuple[str, str]:
        """Return (mode-keyed, legacy-rent-only) cache keys for a search."""
        new_key = f"{source}|{location}|{listing_mode}".lower()
        legacy_key = f"{source}|{location}".lower()
        return new_key, legacy_key

    def _listing_keys(self, source: str, listing_id: str, listing_mode: str) -> tuple[str, str]:
        new_key = f"{source}|{listing_id}|{listing_mode}".lower()
        legacy_key = f"{source}|{listing_id}".lower()
        return new_key, legacy_key

    # Search results caching
    def get_search_results(
        self,
        source: str,
        location: str,
        listing_mode: str | None = None,
    ) -> list[dict] | None:
        """Get cached search results, falling back to legacy un-keyed entries for rent."""
        mode = self._resolve_mode(listing_mode)
        new_key, legacy_key = self._search_keys(source, location, mode)
        candidates: list[str] = [new_key]
        # Legacy un-keyed entries belong to the rent namespace.
        if mode == "rent":
            candidates.append(legacy_key)

        for raw_key in candidates:
            hashed = self._searches._make_cache_key(raw_key)
            path = self._searches._cache_path(hashed)
            result = self._searches._read(path)
            if result is not None:
                return result.get("results") if isinstance(result, dict) else result
            if path.exists():
                try:
                    with open(path) as f:
                        data = json.load(f)
                    return data.get("results")
                except (json.JSONDecodeError, KeyError):
                    path.unlink(missing_ok=True)
        return None

    def set_search_results(
        self,
        source: str,
        location: str,
        results: list[dict],
        listing_mode: str | None = None,
    ):
        """Cache search results under a mode-namespaced key."""
        mode = self._resolve_mode(listing_mode)
        new_key, _ = self._search_keys(source, location, mode)
        hashed = self._searches._make_cache_key(new_key)
        path = self._searches._cache_path(hashed)
        self._searches._write(
            path,
            {
                "source": source,
                "location": location,
                "listing_mode": mode,
                "results": results,
            },
        )

    # Individual listing caching
    def get_listing(
        self,
        source: str,
        listing_id: str,
        listing_mode: str | None = None,
    ) -> dict | None:
        """Get cached listing detail, falling back to legacy un-keyed entries for rent."""
        mode = self._resolve_mode(listing_mode)
        new_key, legacy_key = self._listing_keys(source, listing_id, mode)
        candidates: list[str] = [new_key]
        if mode == "rent":
            candidates.append(legacy_key)

        for raw_key in candidates:
            hashed = self._listings._make_cache_key(raw_key)
            path = self._listings._cache_path(hashed)
            result = self._listings._read(path)
            if result is not None:
                return result.get("listing") if isinstance(result, dict) else result
            if path.exists():
                try:
                    with open(path) as f:
                        data = json.load(f)
                    return data.get("listing")
                except (json.JSONDecodeError, KeyError):
                    path.unlink(missing_ok=True)
        return None

    def set_listing(
        self,
        source: str,
        listing_id: str,
        listing: dict,
        listing_mode: str | None = None,
    ):
        """Cache listing detail under a mode-namespaced key."""
        mode = self._resolve_mode(listing_mode)
        new_key, _ = self._listing_keys(source, listing_id, mode)
        hashed = self._listings._make_cache_key(new_key)
        path = self._listings._cache_path(hashed)
        self._listings._write(
            path,
            {
                "source": source,
                "listing_id": listing_id,
                "listing_mode": mode,
                "listing": listing,
            },
        )

    def get_stats(self) -> dict:
        """Get cache statistics."""
        search_files = list(self._searches.cache_dir.glob("*.json"))
        listing_files = list(self._listings.cache_dir.glob("*.json"))
        return {
            "search_entries": len(search_files),
            "listing_entries": len(listing_files),
            "cache_dir": str(self.cache_dir),
        }

    def clear(self) -> int:
        """Clear all cache entries. Returns number of files deleted."""
        return self._searches.clear() + self._listings.clear()
