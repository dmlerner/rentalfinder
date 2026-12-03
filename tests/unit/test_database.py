"""Unit tests for ListingDatabase."""

import pytest


@pytest.mark.unit
class TestListingDatabase:
    """Unit tests for ListingDatabase class."""

    def test_database_initialization(self, temp_db):
        """Test database and table creation."""
        # Database should be initialized with listings table
        # SQLAlchemy uses engine/session instead of conn
        from sqlalchemy import text

        result = temp_db.session.execute(
            text(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='listings'"
            )
        )
        assert result.fetchone() is not None

    def test_insert_new_listing(self, temp_db):
        """Test inserting a new listing."""
        listing = {
            "listing_id": "test123",
            "source": "apartments.com",
            "title": "Test Apartment",
            "address": "123 Test St",
            "city": "San Diego",
            "state": "CA",
            "price": 2000.0,
            "bedrooms": 2.0,
            "bathrooms": 2.0,
            "url": "https://example.com/test",
        }

        is_new = temp_db.insert_listing(listing)

        assert is_new is True

    def test_update_existing_listing(self, temp_db):
        """Test updating an existing listing."""
        listing = {
            "listing_id": "test123",
            "source": "apartments.com",
            "title": "Test Apartment",
            "price": 2000.0,
        }

        # Insert
        temp_db.insert_listing(listing)

        # Update
        listing["price"] = 2500.0
        is_new = temp_db.insert_listing(listing)

        assert is_new is False

        # Verify update
        listings = temp_db.get_listings()
        assert len(listings) == 1
        assert listings[0]["price"] == 2500.0

    def test_get_listings_no_filter(self, temp_db):
        """Test getting all listings without filters."""
        temp_db.insert_listing(
            {
                "listing_id": "test1",
                "source": "test",
                "city": "San Diego",
                "price": 2000.0,
            }
        )
        temp_db.insert_listing(
            {
                "listing_id": "test2",
                "source": "test",
                "city": "San Diego",
                "price": 3000.0,
            }
        )

        listings = temp_db.get_listings()

        assert len(listings) == 2

    def test_get_listings_with_city_filter(self, temp_db):
        """Test getting listings filtered by city."""
        temp_db.insert_listing(
            {
                "listing_id": "test1",
                "source": "test",
                "city": "San Diego",
                "price": 2000.0,
            }
        )
        temp_db.insert_listing(
            {
                "listing_id": "test2",
                "source": "test",
                "city": "Los Angeles",
                "price": 3000.0,
            }
        )

        listings = temp_db.get_listings(city="San Diego")

        assert len(listings) == 1
        assert listings[0]["city"] == "San Diego"

    def test_get_listings_with_price_filter(self, temp_db):
        """Test getting listings filtered by price range."""
        temp_db.insert_listing(
            {"listing_id": "test1", "source": "test", "price": 1500.0}
        )
        temp_db.insert_listing(
            {"listing_id": "test2", "source": "test", "price": 2500.0}
        )
        temp_db.insert_listing(
            {"listing_id": "test3", "source": "test", "price": 3500.0}
        )

        listings = temp_db.get_listings(min_price=2000.0, max_price=3000.0)

        assert len(listings) == 1
        assert listings[0]["price"] == 2500.0

    def test_get_stats(self, temp_db):
        """Test getting database statistics."""
        temp_db.insert_listing(
            {
                "listing_id": "test1",
                "source": "test",
                "city": "San Diego",
                "price": 2000.0,
            }
        )
        temp_db.insert_listing(
            {
                "listing_id": "test2",
                "source": "test",
                "city": "Los Angeles",
                "price": 3000.0,
            }
        )

        stats = temp_db.get_stats()

        assert stats["total"] == 2
        assert stats["avg_price"] == 2500.0
        assert stats["min_price"] == 2000.0
        assert stats["max_price"] == 3000.0
        assert stats["num_cities"] == 2

    def test_noise_score_fields(self, temp_db):
        """Test storing noise score data."""
        listing = {
            "listing_id": "test123",
            "source": "apartments.com",
            "title": "Test Apartment",
            "noise_score": 75,
            "noise_level": "moderate",
            "traffic_score": 60,
        }

        temp_db.insert_listing(listing)

        listings = temp_db.get_listings()
        assert listings[0]["noise_score"] == 75
        assert listings[0]["noise_level"] == "moderate"
        assert listings[0]["traffic_score"] == 60

    def test_duplicate_listing_id(self, temp_db):
        """Test that duplicate listing IDs update instead of insert."""
        listing1 = {"listing_id": "dup123", "source": "test", "title": "Original"}
        listing2 = {"listing_id": "dup123", "source": "test", "title": "Updated"}

        is_new1 = temp_db.insert_listing(listing1)
        is_new2 = temp_db.insert_listing(listing2)

        assert is_new1 is True
        assert is_new2 is False

        listings = temp_db.get_listings()
        assert len(listings) == 1
        assert listings[0]["title"] == "Updated"

    def test_get_listing_as_model_returns_listing_dataclass(self, temp_db):
        """get_listing_as_model should return Listing, not dict."""
        from src.models.listing import Listing

        # Setup: insert a listing
        temp_db.insert_listing({
            "url": "http://test.com",
            "address": "123 Test St",
            "city": "Oakdale",
            "price": 1500,
        })

        # Get as Listing object
        listing = temp_db.get_listing_as_model(url="http://test.com")

        assert isinstance(listing, Listing)
        assert listing.address == "123 Test St"
        assert listing.price == 1500

    def test_get_listing_as_model_returns_none_for_nonexistent(self, temp_db):
        """get_listing_as_model should return None if listing doesn't exist."""
        listing = temp_db.get_listing_as_model(url="http://nonexistent.com")
        assert listing is None

    def test_get_listings_as_models_returns_listing_list(self, temp_db):
        """get_listings_as_models should return list of Listing objects."""
        from src.models.listing import Listing

        # Setup: insert listings
        temp_db.insert_listing({
            "url": "http://test1.com",
            "address": "123 Test St",
            "city": "Oakdale",
            "price": 1500,
        })
        temp_db.insert_listing({
            "url": "http://test2.com",
            "address": "456 Other St",
            "city": "Oakdale",
            "price": 1800,
        })

        # Get as Listing objects
        listings = temp_db.get_listings_as_models(city="Oakdale")

        assert len(listings) == 2
        assert all(isinstance(l, Listing) for l in listings)
        assert listings[0].city == "Oakdale"

    def test_get_listings_as_models_with_filters(self, temp_db):
        """get_listings_as_models should support price filters."""
        from src.models.listing import Listing

        temp_db.insert_listing({
            "url": "http://cheap.com",
            "address": "Cheap Place",
            "city": "Oakdale",
            "price": 1000,
        })
        temp_db.insert_listing({
            "url": "http://expensive.com",
            "address": "Pricey Place",
            "city": "Oakdale",
            "price": 3000,
        })

        # Filter by price
        listings = temp_db.get_listings_as_models(min_price=1500, max_price=2500)

        assert len(listings) == 0  # Neither match

        listings = temp_db.get_listings_as_models(max_price=1500)
        assert len(listings) == 1
        assert listings[0].price == 1000

    def test_get_listings_with_listing_mode_filter(self, temp_db):
        """Should filter by listing_mode."""
        temp_db.insert_listing({
            "listing_id": "rent1",
            "source": "zillow",
            "listing_mode": "rent",
            "price": 2000,
        })
        temp_db.insert_listing({
            "listing_id": "buy1",
            "source": "zillow",
            "listing_mode": "buy",
            "price": 500000,
        })

        rentals = temp_db.get_listings(listing_mode="rent")
        assert len(rentals) == 1
        assert rentals[0]["listing_mode"] == "rent"

        purchases = temp_db.get_listings(listing_mode="buy")
        assert len(purchases) == 1
        assert purchases[0]["listing_mode"] == "buy"

    def test_get_listings_default_returns_all_modes(self, temp_db):
        """Without filter, should return both rent and buy."""
        temp_db.insert_listing({
            "listing_id": "rent1",
            "source": "zillow",
            "listing_mode": "rent",
        })
        temp_db.insert_listing({
            "listing_id": "buy1",
            "source": "zillow",
            "listing_mode": "buy",
        })

        all_listings = temp_db.get_listings()
        assert len(all_listings) == 2


def test_analyzed_by_column_persisted(temp_db):
    """analyzed_by column should be stored and retrieved."""
    temp_db.insert_listing({
        "listing_id": "test_analyzed_by",
        "url": "http://example.com/test-analyzed-by",
        "address": "123 Test St",
        "city": "Oakdale",
        "analyzed_by": "heuristic",
        "claude_analyzed": True,
    })
    result = temp_db.get_listing_by_url("http://example.com/test-analyzed-by")
    assert result["analyzed_by"] == "heuristic"


def test_analyzed_by_default_is_none(temp_db):
    """analyzed_by should default to None for new listings."""
    temp_db.insert_listing({
        "listing_id": "test_no_analyzed_by",
        "url": "http://example.com/test-no-analyzed-by",
        "address": "456 Test St",
        "city": "Oakdale",
    })
    result = temp_db.get_listing_by_url("http://example.com/test-no-analyzed-by")
    assert result["analyzed_by"] is None
