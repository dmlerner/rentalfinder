"""Tests for cache-to-database synchronization.

Ensures that enriched data from the ListingCache (e.g., sqft from detail fetches)
is properly preserved when listings are inserted/updated in the database.

This catches the bug where:
1. Initial scrape inserts listing without sqft
2. Detail fetch adds sqft to cache
3. Next scrape should update DB with sqft from cache
"""

import shutil
import tempfile

import pytest

from src.cache.listing_cache import ListingCache


@pytest.fixture
def temp_cache():
    """Create a temporary cache directory."""
    cache_dir = tempfile.mkdtemp()
    cache = ListingCache(cache_dir)
    yield cache
    shutil.rmtree(cache_dir)


@pytest.mark.unit
class TestCacheDbSync:
    """Tests for cache-to-database field synchronization."""

    def test_sqft_preserved_from_cache_to_db(self, temp_db, temp_cache):
        """sqft from cache should be preserved when inserting to DB.

        This is the core bug that was found: cache had sqft from detail fetch,
        but DB had None because original scrape didn't include it.
        """
        # Simulate cache having enriched data (e.g., from detail fetch)
        cached_listing = {
            "source": "zillow",
            "address": "123 Test St",
            "city": "Springfield",
            "state": "CA",
            "price": 2000,
            "sqft": 850,  # This is the key field that was being lost
            "bedrooms": 2,
            "bathrooms": 1,
            "url": "https://zillow.com/test",
        }
        temp_cache.set_listing(cached_listing)

        # Verify cache has sqft
        from_cache = temp_cache.get_listing("123 Test St", "Springfield", "CA")
        assert from_cache is not None
        assert from_cache.get("sqft") == 850

        # Insert to DB (simulating scraper pulling from cache)
        temp_db.insert_listing(from_cache)

        # Verify DB has sqft
        listings = temp_db.get_listings()
        assert len(listings) == 1
        assert listings[0].get("sqft") == 850, (
            "sqft should be preserved from cache to DB"
        )

    def test_update_preserves_new_sqft(self, temp_db):
        """Updating a listing should preserve newly added sqft."""
        # Initial insert without sqft
        listing = {
            "source": "zillow",
            "address": "456 Test Ave",
            "city": "Oakdale",
            "state": "CA",
            "price": 1800,
            "url": "https://zillow.com/test2",
        }
        temp_db.insert_listing(listing)

        # Verify no sqft initially
        listings = temp_db.get_listings()
        assert listings[0].get("sqft") is None

        # Update with sqft (simulating sync from cache)
        listing["sqft"] = 700
        temp_db.insert_listing(listing)

        # Verify sqft preserved
        listings = temp_db.get_listings()
        assert len(listings) == 1
        assert listings[0].get("sqft") == 700, "sqft should be preserved after update"

    def test_all_detail_fields_preserved(self, temp_db, temp_cache):
        """All detail-fetched fields should be preserved: sqft, description, image_urls."""
        cached_listing = {
            "source": "zillow",
            "address": "789 Detail Dr",
            "city": "Riverton",
            "state": "CA",
            "price": 2200,
            "sqft": 950,
            "description": "Beautiful home with yard",
            "image_urls": "http://img1.jpg,http://img2.jpg",
            "bedrooms": 3,
            "bathrooms": 2,
            "url": "https://zillow.com/test3",
        }
        temp_cache.set_listing(cached_listing)

        # Get from cache and insert to DB
        from_cache = temp_cache.get_listing("789 Detail Dr", "Riverton", "CA")
        temp_db.insert_listing(from_cache)

        # Verify all fields preserved
        listings = temp_db.get_listings()
        assert len(listings) == 1
        db_listing = listings[0]

        assert db_listing.get("sqft") == 950, "sqft lost"
        assert db_listing.get("description") == "Beautiful home with yard", (
            "description lost"
        )
        assert "img1.jpg" in db_listing.get("image_urls", ""), "image_urls lost"

    def test_cache_enrichment_after_initial_insert(self, temp_db, temp_cache):
        """Simulates the full bug scenario:
        1. Initial scrape inserts listing without sqft
        2. Detail fetch enriches cache with sqft
        3. Re-reading from cache and updating DB should add sqft
        """
        address = "100 Bug Test Ln"
        city = "Lakewood"

        # Step 1: Initial insert without sqft (simulating initial scrape)
        initial_listing = {
            "source": "zillow",
            "address": address,
            "city": city,
            "state": "CA",
            "price": 1900,
            "url": "https://zillow.com/bug-test",
        }
        temp_db.insert_listing(initial_listing)
        temp_cache.set_listing(initial_listing)

        # Verify DB has no sqft
        listings = temp_db.get_listings()
        assert listings[0].get("sqft") is None

        # Step 2: Cache gets enriched (simulating detail fetch)
        enriched_listing = initial_listing.copy()
        enriched_listing["sqft"] = 720
        enriched_listing["description"] = "Cozy cottage"
        temp_cache.set_listing(enriched_listing)

        # Verify cache now has sqft
        from_cache = temp_cache.get_listing(address, city, "CA")
        assert from_cache.get("sqft") == 720

        # Step 3: Re-insert from cache (simulating next scrape or manual sync)
        temp_db.insert_listing(from_cache)

        # Verify DB now has sqft
        listings = temp_db.get_listings()
        assert len(listings) == 1
        assert listings[0].get("sqft") == 720, (
            "sqft should be synced from enriched cache"
        )
        assert listings[0].get("description") == "Cozy cottage", (
            "description should be synced"
        )
