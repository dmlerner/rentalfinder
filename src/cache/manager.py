"""Unified cache management for all application caches."""

from pathlib import Path

from src.cache.apify_cache import ApifyCache
from src.cache.census_cache import CensusCache
from src.cache.distance_cache import DistanceCache
from src.cache.freshness_cache import FreshnessCache
from src.cache.howloud_cache import HowLoudCache
from src.cache.image_cache import ImageCache


class CacheManager:
    """Unified cache management providing a single entry point for all caches.

    This simplifies initialization, provides aggregated stats, and allows
    centralized cache clearing (useful for testing).

    Example:
        manager = CacheManager(base_dir='.cache')

        # Use individual caches
        manager.apify.set_search_results('zillow', 'San Diego', results)
        manager.distance.get(32.7, -117.1, 32.8, -117.2)
        manager.howloud.set(32.7, -117.1, {'score': 75})

        # Get aggregated stats
        stats = manager.get_stats()

        # Clear all caches (e.g., for testing)
        manager.clear_all()
    """

    def __init__(self, base_dir: str | Path = ".cache"):
        """Initialize the cache manager.

        Args:
            base_dir: Base directory for all caches. Each cache type
                     gets its own subdirectory within this.
        """
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

        # Initialize all caches with their subdirectories
        self.apify = ApifyCache(self.base_dir / "apify")
        self.census = CensusCache(self.base_dir / "census")
        self.distance = DistanceCache(self.base_dir / "distance")
        self.howloud = HowLoudCache(self.base_dir / "howloud")
        self.images = ImageCache(self.base_dir / "images")
        self.freshness = FreshnessCache(self.base_dir / "freshness")

    def get_stats(self) -> dict:
        """Get aggregated statistics from all caches.

        Returns:
            Dict with stats from each cache keyed by cache name.
        """
        return {
            "apify": self.apify.get_stats(),
            "census": self.census.get_stats(),
            "distance": self.distance.get_stats(),
            "howloud": self.howloud.get_stats(),
            "images": self.images.get_stats(),
            "freshness": self.freshness.get_stats(),
        }

    def clear_all(self) -> dict:
        """Clear all caches.

        Useful for testing or when a fresh start is needed.

        Returns:
            Dict with number of entries cleared from each cache.
        """
        return {
            "apify": self.apify.clear(),
            "census": self.census.clear(),
            "distance": self.distance.clear(),
            "howloud": self.howloud.clear(),
            "images": self.images.clear_all(),  # ImageCache uses clear_all()
            "freshness": self.freshness.clear(),
        }
