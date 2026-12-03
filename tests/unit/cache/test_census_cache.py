"""Tests for Census cache."""


from src.cache.census_cache import CensusCache


class TestCensusCache:
    """Tests for CensusCache."""

    def test_cache_stores_and_retrieves_tract(self, tmp_path):
        """Test basic set/get for tract lookup."""
        cache = CensusCache(tmp_path)
        cache.set(32.8, -117.1, "06073010100")
        result = cache.get(32.8, -117.1)
        assert result == "06073010100"

    def test_cache_returns_none_for_missing(self, tmp_path):
        """Test cache miss returns None."""
        cache = CensusCache(tmp_path)
        result = cache.get(32.8, -117.1)
        assert result is None

    def test_cache_rounds_coordinates(self, tmp_path):
        """Test coordinates are rounded for cache key consistency."""
        cache = CensusCache(tmp_path)
        cache.set(32.80001234, -117.09998765, "06073010100")
        # Slightly different coordinates should hit the same cache entry
        result = cache.get(32.8, -117.1)
        assert result == "06073010100"

    def test_different_locations_different_cache(self, tmp_path):
        """Different locations have separate cache entries."""
        cache = CensusCache(tmp_path)

        cache.set(32.8, -117.1, "06073010100")
        cache.set(33.0, -117.2, "06073020200")

        result1 = cache.get(32.8, -117.1)
        result2 = cache.get(33.0, -117.2)

        assert result1 == "06073010100"
        assert result2 == "06073020200"

    def test_cache_get_stats(self, tmp_path):
        """Test get_stats returns correct statistics."""
        cache = CensusCache(tmp_path)
        cache.set(32.8, -117.1, "06073010100")
        cache.set(33.0, -117.2, "06073020200")

        stats = cache.get_stats()
        assert stats["total_entries"] == 2
        assert str(tmp_path) in stats["cache_dir"]
        assert "total_size_mb" in stats

    def test_cache_clear(self, tmp_path):
        """Test clear removes all cached entries."""
        cache = CensusCache(tmp_path)
        cache.set(32.8, -117.1, "06073010100")
        cache.set(33.0, -117.2, "06073020200")

        count = cache.clear()
        assert count == 2

        # Verify entries are gone
        assert cache.get(32.8, -117.1) is None
        assert cache.get(33.0, -117.2) is None

    def test_cache_handles_corrupt_file(self, tmp_path):
        """Test cache handles corrupt JSON gracefully."""
        cache = CensusCache(tmp_path)
        cache.set(32.8, -117.1, "06073010100")

        # Corrupt the cache file
        cache_files = list(tmp_path.glob("*.json"))
        assert len(cache_files) == 1
        with open(cache_files[0], "w") as f:
            f.write("not valid json{{{")

        # Should return None and not raise
        result = cache.get(32.8, -117.1)
        assert result is None
