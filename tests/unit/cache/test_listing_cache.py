# tests/unit/test_listing_cache.py
import tempfile


class TestListingCache:
    def test_cache_and_retrieve_listing_by_address(self):
        """Cache a listing by normalized address and retrieve it."""
        from src.cache.listing_cache import ListingCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ListingCache(cache_dir=tmpdir)

            listing = {
                "address": "123 Main St",
                "city": "Springfield",
                "state": "CA",
                "price": 1500,
                "source": "zillow",
            }

            cache.set_listing(listing)

            # Retrieve by same address
            cached = cache.get_listing("123 Main St", "Springfield", "CA")
            assert cached is not None
            assert cached["price"] == 1500

    def test_merge_data_from_multiple_sources(self):
        """When caching same listing twice, merge data (don't overwrite with None)."""
        from src.cache.listing_cache import ListingCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ListingCache(cache_dir=tmpdir)

            # First: search result with price
            search_data = {
                "address": "123 Main St",
                "city": "Springfield",
                "state": "CA",
                "price": 1500,
                "image_urls": None,
            }
            cache.set_listing(search_data)

            # Second: detail result with photos
            detail_data = {
                "address": "123 Main St",
                "city": "Springfield",
                "state": "CA",
                "price": None,  # Detail API doesn't return price
                "image_urls": "http://example.com/photo.jpg",
                "description": "Nice place",
            }
            cache.set_listing(detail_data)

            # Should have BOTH price and photos
            cached = cache.get_listing("123 Main St", "Springfield", "CA")
            assert cached is not None
            assert cached["price"] == 1500  # Kept from search
            assert (
                cached["image_urls"] == "http://example.com/photo.jpg"
            )  # Added from detail
            assert cached["description"] == "Nice place"

    def test_normalize_address_for_matching(self):
        """Addresses should match even with minor formatting differences."""
        from src.cache.listing_cache import ListingCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ListingCache(cache_dir=tmpdir)

            cache.set_listing(
                {
                    "address": "123 Main St.",
                    "city": "Springfield",
                    "state": "CA",
                    "price": 1500,
                }
            )

            # Should match without the period
            cached = cache.get_listing("123 Main St", "Springfield", "CA")
            assert cached is not None
            assert cached["price"] == 1500

    def test_track_which_searches_have_been_done(self):
        """Track search parameters to know what's already been fetched."""
        from src.cache.listing_cache import ListingCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ListingCache(cache_dir=tmpdir)

            # Initially, no searches done
            assert not cache.has_search("zillow", "80001", price_max=2500)

            # Mark a search as done
            cache.mark_search_done("zillow", "80001", price_max=2500, count=50)

            # Now it should be tracked
            assert cache.has_search("zillow", "80001", price_max=2500)

            # Different price range should NOT be tracked
            assert not cache.has_search("zillow", "80001", price_max=2600)

    def test_get_uncovered_price_ranges(self):
        """Identify what price ranges haven't been searched yet."""
        from src.cache.listing_cache import ListingCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ListingCache(cache_dir=tmpdir)

            # Search done for 800-2500
            cache.mark_search_done(
                "zillow", "80001", price_min=800, price_max=2500, count=50
            )

            # If user wants 800-2600, we only need to search 2500-2600
            gaps = cache.get_uncovered_ranges(
                "zillow", "80001", price_min=800, price_max=2600
            )

            assert len(gaps) == 1
            assert gaps[0] == {"price_min": 2500, "price_max": 2600}

    def test_get_all_listings_returns_listings_from_different_search_zips(self):
        """Listings cached from different search zips should all be returned by mode-only query.

        This tests the fix for the overwrite bug: if the same listing is returned
        by two zip searches, filtering by search_zip would miss listings. Since
        search tracking already controls which zips are fetched, we only need
        mode+price filtering on retrieval.
        """
        from src.cache.listing_cache import ListingCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ListingCache(cache_dir=tmpdir)

            # Listing found via zip 80002 (Riverton)
            cache.set_listing({
                "address": "100 Riverton Ave",
                "city": "Riverton",
                "state": "CA",
                "price": 1800,
                "listing_mode": "rent",
                "search_zip": "80002",
            })

            # Listing found via zip 80003 (Fairview)
            cache.set_listing({
                "address": "200 Fairview St",
                "city": "Fairview",
                "state": "CA",
                "price": 1600,
                "listing_mode": "rent",
                "search_zip": "80003",
            })

            # Query by mode only (no search_zip) should return BOTH
            all_rentals = cache.get_all_listings(listing_mode="rent")
            assert len(all_rentals) == 2

            addresses = {l["address"] for l in all_rentals}
            assert "100 Riverton Ave" in addresses
            assert "200 Fairview St" in addresses

    def test_get_all_listings_mode_only_excludes_different_mode(self):
        """Mode-only query should still filter by listing_mode correctly."""
        from src.cache.listing_cache import ListingCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ListingCache(cache_dir=tmpdir)

            cache.set_listing({
                "address": "100 Rental Rd",
                "city": "Oakdale",
                "state": "CA",
                "price": 1500,
                "listing_mode": "rent",
            })

            cache.set_listing({
                "address": "200 Sale Ln",
                "city": "Oakdale",
                "state": "CA",
                "price": 300000,
                "listing_mode": "buy",
            })

            rentals = cache.get_all_listings(listing_mode="rent")
            assert len(rentals) == 1
            assert rentals[0]["address"] == "100 Rental Rd"

            buys = cache.get_all_listings(listing_mode="buy")
            assert len(buys) == 1
            assert buys[0]["address"] == "200 Sale Ln"

    def test_default_ttl_is_infinite_no_expiration(self):
        """ListingCache must keep entries forever by default.

        Every cache hit saves a $0.003 Apify detail fetch — we never want
        to silently re-pay for data we already have. Pin this so a
        "ttl_days=30" default can't sneak back in.
        """
        from src.cache.listing_cache import ListingCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ListingCache(cache_dir=tmpdir)
            assert cache.ttl is None, (
                f"ListingCache TTL must default to infinite, got {cache.ttl!r}"
            )
            # An impossibly-old timestamp must still resolve as not-expired.
            assert cache._is_expired("1970-01-01T00:00:00") is False

    def test_explicit_ttl_days_still_supported(self):
        """Explicit ``ttl_days=N`` is still honored for callers that want
        a window (tests + future use cases)."""
        from datetime import timedelta

        from src.cache.listing_cache import ListingCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ListingCache(cache_dir=tmpdir, ttl_days=7)
            assert cache.ttl == timedelta(days=7)
            assert cache._is_expired("1970-01-01T00:00:00") is True


class TestApifyCacheTTL:
    """Pin the same infinite-by-default contract on ApifyCache, which composes
    BaseJsonCache for both search-results and listing-details caches."""

    def test_apify_cache_default_ttl_is_infinite(self):
        from src.cache.apify_cache import ApifyCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ApifyCache(cache_dir=tmpdir)
            assert cache._searches.ttl is None
            assert cache._listings.ttl is None

    def test_apify_cache_explicit_ttl_still_supported(self):
        from datetime import timedelta

        from src.cache.apify_cache import ApifyCache

        with tempfile.TemporaryDirectory() as tmpdir:
            cache = ApifyCache(cache_dir=tmpdir, ttl_days=14)
            assert cache._searches.ttl == timedelta(days=14)
            assert cache._listings.ttl == timedelta(days=14)
