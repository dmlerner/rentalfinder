"""Tests for the unified CacheManager."""

from pathlib import Path

import pytest

from src.cache.apify_cache import ApifyCache
from src.cache.census_cache import CensusCache
from src.cache.distance_cache import DistanceCache
from src.cache.freshness_cache import FreshnessCache
from src.cache.howloud_cache import HowLoudCache
from src.cache.image_cache import ImageCache
from src.cache.manager import CacheManager


class TestCacheManagerInit:
    """Test CacheManager initialization."""

    def test_cache_manager_provides_all_caches(self, temp_cache_dir):
        """CacheManager should provide access to all cache types."""
        manager = CacheManager(base_dir=temp_cache_dir)
        assert manager.apify is not None
        assert manager.census is not None
        assert manager.distance is not None
        assert manager.howloud is not None
        assert manager.images is not None
        assert manager.freshness is not None

    def test_cache_types_are_correct(self, temp_cache_dir):
        """Each cache should be the correct type."""
        manager = CacheManager(base_dir=temp_cache_dir)
        assert isinstance(manager.apify, ApifyCache)
        assert isinstance(manager.census, CensusCache)
        assert isinstance(manager.distance, DistanceCache)
        assert isinstance(manager.howloud, HowLoudCache)
        assert isinstance(manager.images, ImageCache)
        assert isinstance(manager.freshness, FreshnessCache)

    def test_creates_base_directory(self, temp_cache_dir):
        """CacheManager should create the base directory if needed."""
        base_dir = Path(temp_cache_dir) / "nested" / "cache"
        manager = CacheManager(base_dir=base_dir)
        assert base_dir.exists()

    def test_cache_dirs_are_subdirectories(self, temp_cache_dir):
        """Each cache should use a subdirectory of the base dir."""
        manager = CacheManager(base_dir=temp_cache_dir)
        base = Path(temp_cache_dir)

        # Check that cache directories are under base_dir
        assert Path(manager.apify.cache_dir).parent == base
        assert Path(manager.census.cache_dir).parent == base
        assert Path(manager.distance.cache_dir).parent == base
        assert Path(manager.howloud.cache_dir).parent == base
        assert Path(manager.images.cache_dir).parent == base
        assert Path(manager.freshness.cache_dir).parent == base


class TestCacheManagerStats:
    """Test CacheManager.get_stats()."""

    def test_get_stats_returns_all_caches(self, temp_cache_dir):
        """get_stats should return stats for all caches."""
        manager = CacheManager(base_dir=temp_cache_dir)
        stats = manager.get_stats()

        assert "apify" in stats
        assert "census" in stats
        assert "distance" in stats
        assert "howloud" in stats
        assert "images" in stats
        assert "freshness" in stats

    def test_get_stats_reflects_cache_usage(self, temp_cache_dir):
        """Stats should reflect actual cache usage."""
        manager = CacheManager(base_dir=temp_cache_dir)

        # Add some data to caches
        manager.apify.set_search_results("test_source", "test_location", [{"id": "1"}])
        manager.distance.set(
            32.0, -117.0, 33.0, -118.0, {"duration": 3600, "distance": 100000}
        )
        manager.howloud.set(32.123, -117.456, {"score": 75})
        manager.images.mark_downloaded(
            "listing1", "http://example.com/img.jpg", "/local/path.jpg"
        )
        manager.freshness.set("listing1", True)

        stats = manager.get_stats()

        # Verify stats reflect the data we added
        assert stats["apify"]["search_entries"] >= 1
        assert stats["distance"]["total_entries"] >= 1
        assert stats["howloud"]["total_entries"] >= 1
        assert stats["images"]["total_entries"] >= 1
        assert stats["freshness"]["total"] >= 1


class TestCacheManagerClearAll:
    """Test CacheManager.clear_all()."""

    def test_clear_all_empties_caches(self, temp_cache_dir):
        """clear_all should empty all caches."""
        manager = CacheManager(base_dir=temp_cache_dir)

        # Add some data to caches
        manager.apify.set_search_results("test_source", "test_location", [{"id": "1"}])
        manager.distance.set(
            32.0, -117.0, 33.0, -118.0, {"duration": 3600, "distance": 100000}
        )
        manager.howloud.set(32.123, -117.456, {"score": 75})
        manager.images.mark_downloaded(
            "listing1", "http://example.com/img.jpg", "/local/path.jpg"
        )
        manager.freshness.set("listing1", True)

        # Clear all
        manager.clear_all()

        # Verify caches are empty
        assert manager.apify.get_search_results("test_source", "test_location") is None
        assert manager.distance.get(32.0, -117.0, 33.0, -118.0) is None
        assert manager.howloud.get(32.123, -117.456) is None
        assert not manager.images.is_downloaded(
            "listing1", "http://example.com/img.jpg"
        )
        assert manager.freshness.get("listing1") is None


class TestCacheManagerUsability:
    """Test that CacheManager is usable in practice."""

    def test_can_use_caches_through_manager(self, temp_cache_dir):
        """Should be able to use caches normally through the manager."""
        manager = CacheManager(base_dir=temp_cache_dir)

        # Test apify cache
        manager.apify.set_search_results("zillow", "San Diego, CA", [{"id": "z1"}])
        results = manager.apify.get_search_results("zillow", "San Diego, CA")
        assert results == [{"id": "z1"}]

        # Test distance cache
        manager.distance.set(32.7, -117.1, 32.8, -117.2, {"duration": 1800})
        result = manager.distance.get(32.7, -117.1, 32.8, -117.2)
        assert result == {"duration": 1800}

        # Test howloud cache
        manager.howloud.set(32.7, -117.1, {"overall": 85})
        result = manager.howloud.get(32.7, -117.1)
        assert result == {"overall": 85}

        # Test image cache
        manager.images.mark_downloaded("listing123", "http://img.jpg", "/cache/img.jpg")
        assert manager.images.is_downloaded("listing123", "http://img.jpg")

        # Test freshness cache
        manager.freshness.set("listing456", True)
        assert manager.freshness.get("listing456") is True
