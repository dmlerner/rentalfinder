"""Apify cache must namespace by listing_mode so rent / buy / sold don't collide."""

import pytest

from src.cache.apify_cache import ApifyCache


@pytest.fixture
def cache(tmp_path):
    return ApifyCache(cache_dir=tmp_path / "apify_cache")


def test_search_results_isolated_by_listing_mode(cache):
    cache.set_search_results("zillow", "92130", [{"id": "rent-1"}], listing_mode="rent")
    cache.set_search_results("zillow", "92130", [{"id": "sold-1"}], listing_mode="sold")

    rent_hits = cache.get_search_results("zillow", "92130", listing_mode="rent")
    sold_hits = cache.get_search_results("zillow", "92130", listing_mode="sold")

    assert rent_hits == [{"id": "rent-1"}]
    assert sold_hits == [{"id": "sold-1"}]


def test_listing_isolated_by_listing_mode(cache):
    cache.set_listing("zillow", "12345", {"price": 2500}, listing_mode="rent")
    cache.set_listing("zillow", "12345", {"price": 1850000}, listing_mode="sold")

    rent = cache.get_listing("zillow", "12345", listing_mode="rent")
    sold = cache.get_listing("zillow", "12345", listing_mode="sold")

    assert rent == {"price": 2500}
    assert sold == {"price": 1850000}


def test_default_mode_is_rent_for_back_compat(cache):
    """Old callers that don't pass listing_mode see the rent namespace."""
    cache.set_search_results("zillow", "92130", [{"id": "rent-only"}], listing_mode="rent")
    assert cache.get_search_results("zillow", "92130") == [{"id": "rent-only"}]


def test_unkeyed_legacy_cache_entry_still_readable_for_rent(cache, tmp_path):
    """Cache files written before the mode-aware schema (no listing_mode in key)
    must still be readable for legacy rent reads."""
    # Manually write a legacy-shaped entry under the rent key.
    raw_key = "zillow|92130".lower()
    hashed = cache._searches._make_cache_key(raw_key)
    path = cache._searches._cache_path(hashed)
    cache._searches._write(path, {"source": "zillow", "location": "92130", "results": [{"id": "legacy"}]})
    # Rent reads (default) should pick it up.
    assert cache.get_search_results("zillow", "92130") == [{"id": "legacy"}]
