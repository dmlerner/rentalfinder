"""Unified listing cache - stores listings by normalized address, merges data from multiple sources."""

import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


def normalize_address(address: str) -> str:
    """Normalize address for consistent matching.

    - Lowercase
    - Remove trailing punctuation
    - Normalize common abbreviations
    - Remove extra whitespace
    """
    if not address:
        return ""

    addr = address.lower().strip()

    # Remove trailing punctuation
    addr = re.sub(r"[.,]+$", "", addr)

    # Normalize common abbreviations
    replacements = [
        (r"\bstreet\b", "st"),
        (r"\bavenue\b", "ave"),
        (r"\bdrive\b", "dr"),
        (r"\broad\b", "rd"),
        (r"\bboulevard\b", "blvd"),
        (r"\blane\b", "ln"),
        (r"\bcourt\b", "ct"),
        (r"\bapartment\b", "apt"),
        (r"\bunit\b", "#"),
        (r"\bnumber\b", "#"),
        (r"\bno\.\s*", "#"),
    ]
    for pattern, replacement in replacements:
        addr = re.sub(pattern, replacement, addr)

    # Normalize whitespace
    addr = re.sub(r"\s+", " ", addr)

    return addr


class ListingCache:
    """Cache listings by normalized address, merging data from multiple sources."""

    def __init__(self, cache_dir: str | Path = ".listing_cache", ttl_days: int | None = None):
        """Cache normalized listing dicts by address.

        ``ttl_days=None`` (the default) keeps entries forever. This is the
        cache that gates Apify's per-detail charge — every cached listing
        we hit saves a $0.003 detail fetch. Listings rarely change in ways
        that matter for market research (price drift is acceptable, sale
        status is handled by the verify_freshness phase), so we keep them
        indefinitely. Invalidate manually by deleting the cache directory.
        Pass an int to ``ttl_days`` to re-introduce expiration.
        """
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)
        # `None` = infinite. Any non-None value is the configured window.
        self.ttl = timedelta(days=ttl_days) if ttl_days is not None else None

        # Search tracking file
        self._searches_file = self.cache_dir / "_searches.json"
        self._searches = self._load_searches()

    def _make_key(self, address: str, city: str, state: str) -> str:
        """Generate cache key from normalized address components."""
        normalized = f"{normalize_address(address)}|{city.lower().strip()}|{state.lower().strip()}"
        return hashlib.md5(normalized.encode()).hexdigest()

    def _get_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json"

    def _is_expired(self, cached_at: str) -> bool:
        if self.ttl is None:
            return False
        if self.ttl.total_seconds() == 0:
            return True
        if not cached_at:
            return True  # No timestamp means expired
        try:
            cached_time = datetime.fromisoformat(cached_at)
            return datetime.now() - cached_time > self.ttl
        except ValueError:
            return True  # Invalid timestamp means expired

    def get_listing(self, address: str, city: str, state: str) -> dict[str, Any] | None:
        """Get cached listing by address."""
        key = self._make_key(address, city, state)
        path = self._get_path(key)

        if not path.exists():
            return None

        try:
            with open(path) as f:
                data = json.load(f)
            if self._is_expired(data.get("cached_at", "")):
                path.unlink()
                return None
            return data.get("listing")
        except (json.JSONDecodeError, KeyError):
            path.unlink()
            return None

    def set_listing(self, listing: dict[str, Any]) -> None:
        """Cache a listing, merging with existing data if present."""
        address = listing.get("address", "")
        city = listing.get("city", "")
        state = listing.get("state", "CA")

        if not address or not city:
            return  # Can't cache without address

        key = self._make_key(address, city, state)
        path = self._get_path(key)

        # Get existing data to merge
        existing = self.get_listing(address, city, state) or {}

        # Merge: new non-None values overwrite, but don't overwrite with None
        merged = existing.copy()
        for k, v in listing.items():
            if v is not None:
                merged[k] = v

        # Write merged data
        with open(path, "w") as f:
            json.dump(
                {
                    "cached_at": datetime.now().isoformat(),
                    "listing": merged,
                },
                f,
                indent=2,
            )

    def get_all_listings(
        self, city: str | None = None, zip_code: str | None = None,
        listing_mode: str | None = None,
    ) -> list[dict[str, Any]]:
        """Get all cached listings, optionally filtered by city, zip, or listing mode.

        Args:
            city: Filter by city name (case-insensitive)
            zip_code: Filter by listing's actual zip code
            listing_mode: Filter by "rent" or "buy"
        """
        listings = []
        for path in self.cache_dir.glob("*.json"):
            # Skip metadata files (start with underscore)
            if path.name.startswith("_"):
                continue
            try:
                with open(path) as f:
                    data = json.load(f)
                if self._is_expired(data.get("cached_at", "")):
                    path.unlink()
                    continue
                listing = data.get("listing", {})

                # Apply filters
                if city and listing.get("city", "").lower() != city.lower():
                    continue
                if zip_code and listing.get("zip_code") != zip_code:
                    continue
                if listing_mode and listing.get("listing_mode", "rent") != listing_mode:
                    continue

                # Self-heal stale sold_date formats (epoch-ms → YYYY-MM-DD).
                # Older cache entries pre-date the normalizer fix and store
                # sold_date as int milliseconds; coerce on read.
                if listing.get("listing_mode") == "sold" and listing.get("sold_date") is not None:
                    from src.pipeline.apify_normalizer import _normalize_sold_date
                    fixed = _normalize_sold_date(listing["sold_date"])
                    if fixed and fixed != listing["sold_date"]:
                        listing["sold_date"] = fixed

                listings.append(listing)
            except (json.JSONDecodeError, KeyError):
                path.unlink()
        return listings

    def has_listing(self, address: str, city: str, state: str = "CA") -> bool:
        """Check if a listing is cached."""
        return self.get_listing(address, city, state) is not None

    def _load_searches(self) -> dict[str, Any]:
        """Load search tracking data."""
        if self._searches_file.exists():
            try:
                with open(self._searches_file) as f:
                    return json.load(f)
            except json.JSONDecodeError:
                pass
        return {"searches": []}

    def _save_searches(self):
        """Save search tracking data."""
        with open(self._searches_file, "w") as f:
            json.dump(self._searches, f, indent=2)

    def _make_search_key(self, source: str, zip_code: str, **params) -> str:
        """Create a unique key for a search configuration."""
        param_str = "_".join(
            f"{k}={v}" for k, v in sorted(params.items()) if v is not None
        )
        return f"{source}|{zip_code}|{param_str}"

    def has_search(self, source: str, zip_code: str, **params) -> bool:
        """Check if a specific search has been done."""
        key = self._make_search_key(source, zip_code, **params)
        return any(s["key"] == key for s in self._searches.get("searches", []))

    def mark_search_done(self, source: str, zip_code: str, count: int, **params):
        """Mark a search as completed."""
        key = self._make_search_key(source, zip_code, **params)

        # Remove old entry if exists
        self._searches["searches"] = [
            s for s in self._searches.get("searches", []) if s["key"] != key
        ]

        # Add new entry
        self._searches["searches"].append(
            {
                "key": key,
                "source": source,
                "zip_code": zip_code,
                "params": params,
                "count": count,
                "done_at": datetime.now().isoformat(),
            }
        )
        self._save_searches()

    def get_uncovered_ranges(
        self,
        source: str,
        zip_code: str,
        price_min: int = 0,
        price_max: int = 10000,
        for_rent: bool | None = None,
        listing_mode: str | None = None,
    ) -> list[dict[str, int]]:
        """Find price ranges not yet searched for this zip code and mode.

        Either `listing_mode` (preferred) or `for_rent` (legacy) must be
        provided. Pre-existing cache entries stored only `for_rent`; we match
        them by deriving listing_mode from the stored for_rent value when
        `listing_mode` is missing from the stored params.
        """
        if listing_mode is None:
            if for_rent is None:
                listing_mode = "rent"  # legacy default
            else:
                listing_mode = "rent" if for_rent else "buy"

        def _entry_mode(entry: dict) -> str:
            params = entry.get("params", {})
            mode = params.get("listing_mode")
            if mode:
                return mode
            return "rent" if params.get("for_rent", True) else "buy"

        searches = [
            s
            for s in self._searches.get("searches", [])
            if s["source"] == source
            and s["zip_code"] == zip_code
            and _entry_mode(s) == listing_mode
        ]

        if not searches:
            return [{"price_min": price_min, "price_max": price_max}]

        # Build list of covered ranges
        covered = []
        for s in searches:
            params = s.get("params", {})
            covered.append(
                {
                    "min": params.get("price_min", 0),
                    "max": params.get("price_max", 10000),
                }
            )

        # Find gaps
        # Sort by min price
        covered.sort(key=lambda x: x["min"])

        gaps = []
        current_pos = price_min

        for c in covered:
            if c["min"] > current_pos:
                # Gap before this range
                gaps.append(
                    {"price_min": current_pos, "price_max": min(c["min"], price_max)}
                )
            current_pos = max(current_pos, c["max"])

        # Gap at end?
        if current_pos < price_max:
            gaps.append({"price_min": current_pos, "price_max": price_max})

        return gaps

    def get_last_search_time(self, source: str, zip_code: str) -> datetime | None:
        """Get the most recent search time for a source/zip combination.

        Returns None if never searched.
        """
        searches = [
            s
            for s in self._searches.get("searches", [])
            if s["source"] == source and s["zip_code"] == zip_code
        ]

        if not searches:
            return None

        # Find most recent
        latest = max(searches, key=lambda s: s.get("done_at", ""))
        try:
            return datetime.fromisoformat(latest["done_at"])
        except (ValueError, KeyError):
            return None

    def get_incremental_days_filter(self, source: str, zip_code: str) -> str:
        """Calculate the optimal daysOnZillow filter for incremental search.

        If we searched 3 days ago, we only need listings from the last 7 days
        (the smallest bucket that covers 3 days).

        Available Zillow buckets: "1", "7", "14", "30", "90", "" (all)

        Returns:
            daysOnZillow filter value, or "" for full search
        """
        last_search = self.get_last_search_time(source, zip_code)

        if last_search is None:
            # Never searched - need full search, use 90 days to capture most listings
            # (Only 8% of listings are >90 days old based on our data)
            return "90"

        days_since = (datetime.now() - last_search).days

        # Pick smallest bucket that covers the gap
        # Add 1 day buffer for safety (listings posted late in the day, etc.)
        days_needed = days_since + 1

        if days_needed <= 1:
            return "1"
        elif days_needed <= 7:
            return "7"
        elif days_needed <= 14:
            return "14"
        elif days_needed <= 30:
            return "30"
        elif days_needed <= 90:
            return "90"
        else:
            # More than 90 days - need full refresh
            return ""
