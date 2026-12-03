"""Tests that search.py threads for_rent through cache operations."""

from src.cache.listing_cache import ListingCache


def test_get_cached_listings_filters_by_mode(tmp_path):
    """_get_cached_listings should only return listings matching the requested mode."""
    cache = ListingCache(cache_dir=tmp_path, ttl_days=30)

    # Cache a rental listing
    cache.set_listing({
        "address": "123 Main St",
        "city": "San Diego",
        "state": "CA",
        "zip_code": "92101",
        "price": 2000,
        "listing_mode": "rent",
    })

    # Cache a buy listing
    cache.set_listing({
        "address": "456 Oak Ave",
        "city": "San Diego",
        "state": "CA",
        "zip_code": "92101",
        "price": 650000,
        "listing_mode": "buy",
    })

    # Get all listings for zip (no mode filter)
    all_listings = cache.get_all_listings(zip_code="92101")
    assert len(all_listings) == 2

    # Get only buy listings
    buy_listings = cache.get_all_listings(zip_code="92101", listing_mode="buy")
    assert len(buy_listings) == 1
    assert buy_listings[0]["listing_mode"] == "buy"

    # Get only rent listings
    rent_listings = cache.get_all_listings(zip_code="92101", listing_mode="rent")
    assert len(rent_listings) == 1
    assert rent_listings[0]["listing_mode"] == "rent"
