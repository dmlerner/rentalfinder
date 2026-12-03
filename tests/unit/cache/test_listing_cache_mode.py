"""Tests that ListingCache distinguishes rent vs buy searches."""

from src.cache.listing_cache import ListingCache


def _make_cache(tmp_path):
    return ListingCache(cache_dir=tmp_path, ttl_days=30)


def test_search_key_includes_for_rent(tmp_path):
    """Rent and buy searches for same zip should have different keys."""
    cache = _make_cache(tmp_path)
    rent_key = cache._make_search_key(
        "zillow", "92101", price_min=0, price_max=5000, for_rent=True
    )
    buy_key = cache._make_search_key(
        "zillow", "92101", price_min=0, price_max=5000, for_rent=False
    )
    assert rent_key != buy_key


def test_search_key_same_for_rent_true(tmp_path):
    """Two rent searches with same params should have same key."""
    cache = _make_cache(tmp_path)
    key1 = cache._make_search_key(
        "zillow", "92101", price_min=800, price_max=5000, for_rent=True
    )
    key2 = cache._make_search_key(
        "zillow", "92101", price_min=800, price_max=5000, for_rent=True
    )
    assert key1 == key2


def test_uncovered_ranges_separates_rent_buy(tmp_path):
    """A completed rent search should NOT cover a buy search."""
    cache = _make_cache(tmp_path)
    cache.mark_search_done(
        "zillow", "92101", count=50, price_min=800, price_max=5000, for_rent=True
    )
    gaps = cache.get_uncovered_ranges(
        "zillow", "92101", price_min=0, price_max=800000, for_rent=False
    )
    assert len(gaps) > 0
    assert gaps[0]["price_min"] == 0
    assert gaps[0]["price_max"] == 800000


def test_uncovered_ranges_same_mode_is_covered(tmp_path):
    """A completed rent search SHOULD cover another rent search in same range."""
    cache = _make_cache(tmp_path)
    cache.mark_search_done(
        "zillow", "92101", count=50, price_min=800, price_max=5000, for_rent=True
    )
    gaps = cache.get_uncovered_ranges(
        "zillow", "92101", price_min=800, price_max=5000, for_rent=True
    )
    assert len(gaps) == 0
