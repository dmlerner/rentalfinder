"""Tests for BaseJsonCache - shared JSON file cache behavior."""

from datetime import timedelta
from pathlib import Path

import pytest

from src.cache.base import BaseJsonCache


class TestBaseJsonCache:
    def test_init_creates_directory(self, temp_cache_dir):
        subdir = Path(temp_cache_dir) / "subcache"
        BaseJsonCache(cache_dir=subdir)
        assert subdir.exists()

    def test_set_and_get(self, temp_cache_dir):
        cache = BaseJsonCache(cache_dir=temp_cache_dir)
        cache.set("mykey", {"value": 42})
        result = cache.get("mykey")
        assert result == {"value": 42}

    def test_get_missing_returns_none(self, temp_cache_dir):
        cache = BaseJsonCache(cache_dir=temp_cache_dir)
        assert cache.get("nonexistent") is None

    def test_ttl_expiration(self, temp_cache_dir):
        cache = BaseJsonCache(cache_dir=temp_cache_dir, ttl=timedelta(seconds=0))
        cache.set("mykey", {"value": 42})
        assert cache.get("mykey") is None

    def test_no_ttl_means_permanent(self, temp_cache_dir):
        cache = BaseJsonCache(cache_dir=temp_cache_dir, ttl=None)
        cache.set("mykey", {"value": 42})
        assert cache.get("mykey") == {"value": 42}

    def test_clear(self, temp_cache_dir):
        cache = BaseJsonCache(cache_dir=temp_cache_dir)
        cache.set("a", {"v": 1})
        cache.set("b", {"v": 2})
        deleted = cache.clear()
        assert deleted == 2
        assert cache.get("a") is None

    def test_get_stats(self, temp_cache_dir):
        cache = BaseJsonCache(cache_dir=temp_cache_dir)
        cache.set("a", {"v": 1})
        cache.set("b", {"v": 2})
        stats = cache.get_stats()
        assert stats["total_entries"] == 2
        assert stats["total_size_mb"] >= 0  # small files may round to 0.0
        assert stats["cache_dir"] == str(Path(temp_cache_dir))

    def test_corrupt_file_removed_on_get(self, temp_cache_dir):
        cache = BaseJsonCache(cache_dir=temp_cache_dir)
        corrupt_path = Path(temp_cache_dir) / f"{cache._make_cache_key('bad')}.json"
        corrupt_path.write_text("not json{{{")
        assert cache.get("bad") is None
        assert not corrupt_path.exists()
