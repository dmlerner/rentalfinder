# tests/unit/cache/test_freshness_cache.py
"""Tests for FreshnessCache - caching freshness check results to avoid repeated HTTP requests."""

import tempfile
from datetime import datetime, timedelta
from pathlib import Path


class TestFreshnessCacheIntegration:
    """Test integration of FreshnessCache with verify_listing_freshness."""

    def test_verify_freshness_uses_cache(self):
        """verify_listing_freshness should use cache to avoid HTTP requests."""
        from unittest.mock import Mock, patch

        from src.cache.freshness_cache import FreshnessCache
        from src.pipeline.output.freshness import verify_listing_freshness

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = FreshnessCache(tmpdir, ttl_hours=24)

            # Pre-cache a result
            url = "https://sandiego.craigslist.org/csd/apa/d/listing/123.html"
            cache.set(url, is_fresh=True)

            # Mock the sheets client
            mock_sheets = Mock()
            mock_sheets.read_all.return_value = [{"URL": url, "Status": ""}]

            # Mock the HTTP check function - should NOT be called for cached entries
            with patch(
                "src.pipeline.output.freshness.check_craigslist_freshness"
            ) as mock_check:
                stats = verify_listing_freshness(
                    mock_sheets, max_checks=50, cache=cache
                )

                # HTTP check should not be called since we have a cached result
                mock_check.assert_not_called()

                # Should count as cached
                assert stats["cached_count"] == 1
                assert stats["active_count"] == 1

    def test_verify_freshness_caches_new_checks(self):
        """verify_listing_freshness should cache new HTTP check results."""
        from unittest.mock import Mock, patch

        from src.cache.freshness_cache import FreshnessCache
        from src.freshness_checker import FreshnessResult
        from src.pipeline.output.freshness import verify_listing_freshness

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = FreshnessCache(tmpdir, ttl_hours=24)

            url = "https://sandiego.craigslist.org/csd/apa/d/listing/456.html"

            # Mock the sheets client
            mock_sheets = Mock()
            mock_sheets.read_all.return_value = [{"URL": url, "Status": ""}]

            # Mock the HTTP check to return ACTIVE
            with patch(
                "src.pipeline.output.freshness.check_craigslist_freshness"
            ) as mock_check:
                mock_check.return_value = FreshnessResult.ACTIVE

                verify_listing_freshness(mock_sheets, max_checks=50, cache=cache)

                # The result should now be cached
                assert not cache.needs_check(url)
                assert cache.get(url) == True


class TestFreshnessCache:
    def test_freshness_cache_avoids_recheck(self):
        """Cache freshness check results and avoid rechecking."""
        from src.cache.freshness_cache import FreshnessCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = FreshnessCache(tmpdir, ttl_hours=24)
            cache.set("listing_123", is_fresh=True)
            assert cache.get("listing_123") == True
            assert not cache.needs_check("listing_123")

    def test_cache_expired_listing(self):
        """Can cache a listing that's been marked as expired."""
        from src.cache.freshness_cache import FreshnessCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = FreshnessCache(tmpdir, ttl_hours=24)
            cache.set("listing_456", is_fresh=False)
            assert cache.get("listing_456") == False
            assert not cache.needs_check("listing_456")

    def test_needs_check_for_unknown_listing(self):
        """Uncached listings need a freshness check."""
        from src.cache.freshness_cache import FreshnessCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = FreshnessCache(tmpdir, ttl_hours=24)
            assert cache.needs_check("never_seen_listing")
            assert cache.get("never_seen_listing") is None

    def test_ttl_expiration(self):
        """Cache entries expire after TTL."""
        import json

        from src.cache.freshness_cache import FreshnessCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = FreshnessCache(tmpdir, ttl_hours=1)
            cache.set("listing_old", is_fresh=True)

            # Manually backdate the cache entry
            cache_path = Path(tmpdir) / "listing_old.json"
            with open(cache_path) as f:
                data = json.load(f)

            # Set cached_at to 2 hours ago
            old_time = datetime.now() - timedelta(hours=2)
            data["cached_at"] = old_time.isoformat()

            with open(cache_path, "w") as f:
                json.dump(data, f)

            # Should now need a check (expired)
            assert cache.needs_check("listing_old")
            assert cache.get("listing_old") is None

    def test_cache_with_url(self):
        """Can cache using URL as the listing ID."""
        from src.cache.freshness_cache import FreshnessCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = FreshnessCache(tmpdir, ttl_hours=24)
            url = "https://sandiego.craigslist.org/csd/apa/d/el-cajon-charming-1bed/7832940123.html"
            cache.set(url, is_fresh=True)
            assert cache.get(url) == True
            assert not cache.needs_check(url)

    def test_clear_expired(self):
        """Can clear expired entries."""
        import json

        from src.cache.freshness_cache import FreshnessCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = FreshnessCache(tmpdir, ttl_hours=1)

            # Add fresh entry
            cache.set("fresh_listing", is_fresh=True)

            # Add expired entry
            cache.set("old_listing", is_fresh=True)
            cache_path = Path(tmpdir) / "old_listing.json"
            with open(cache_path) as f:
                data = json.load(f)
            data["cached_at"] = (datetime.now() - timedelta(hours=2)).isoformat()
            with open(cache_path, "w") as f:
                json.dump(data, f)

            # Clear expired
            cache.clear_expired()

            # Fresh entry should still exist
            assert not cache.needs_check("fresh_listing")
            # Old entry should be gone
            assert cache.needs_check("old_listing")

    def test_get_stats(self):
        """Can get cache statistics."""
        from src.cache.freshness_cache import FreshnessCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = FreshnessCache(tmpdir, ttl_hours=24)
            cache.set("listing_1", is_fresh=True)
            cache.set("listing_2", is_fresh=False)
            cache.set("listing_3", is_fresh=True)

            stats = cache.get_stats()
            assert stats["total"] == 3
            assert stats["fresh_count"] == 2
            assert stats["expired_count"] == 1
