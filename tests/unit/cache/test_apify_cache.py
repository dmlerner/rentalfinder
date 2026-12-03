"""Tests for Apify result caching."""



from src.cache.apify_cache import ApifyCache


class TestApifyCache:
    """Tests for ApifyCache."""

    def test_cache_miss_returns_none(self, tmp_path):
        """Cache miss returns None."""
        cache = ApifyCache(cache_dir=tmp_path)
        result = cache.get_search_results("apartments", "Oakdale, CA")
        assert result is None

    def test_cache_hit_returns_data(self, tmp_path):
        """Cache hit returns stored data."""
        cache = ApifyCache(cache_dir=tmp_path)
        data = [{"id": "abc123", "price": 1500}]
        cache.set_search_results("apartments", "Oakdale, CA", data)

        result = cache.get_search_results("apartments", "Oakdale, CA")
        assert result == data

    def test_different_locations_different_cache(self, tmp_path):
        """Different locations have separate cache entries."""
        cache = ApifyCache(cache_dir=tmp_path)

        cache.set_search_results("apartments", "Oakdale, CA", [{"id": "1"}])
        cache.set_search_results("apartments", "Riverton, CA", [{"id": "2"}])

        oakdale = cache.get_search_results("apartments", "Oakdale, CA")
        riverton = cache.get_search_results("apartments", "Riverton, CA")

        assert oakdale == [{"id": "1"}]
        assert riverton == [{"id": "2"}]

    def test_listing_cache(self, tmp_path):
        """Individual listing caching works."""
        cache = ApifyCache(cache_dir=tmp_path)

        listing = {"id": "abc123", "price": 1500, "beds": 2, "amenities": ["pool"]}
        cache.set_listing("apartments", "abc123", listing)

        result = cache.get_listing("apartments", "abc123")
        assert result == listing

    def test_cache_expiry(self, tmp_path):
        """Expired cache entries return None."""
        cache = ApifyCache(cache_dir=tmp_path, ttl_days=0)  # Immediate expiry
        cache.set_search_results("apartments", "Oakdale, CA", [{"id": "1"}])

        # Should be expired
        result = cache.get_search_results("apartments", "Oakdale, CA")
        assert result is None
