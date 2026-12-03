"""Tests for Listing dataclass and ListingModel SQLAlchemy model."""

import pytest
from src.models.listing import Listing, ListingStatus


def test_listing_creation():
    listing = Listing(
        url="https://example.com/apt1",
        address="123 Main St",
        city="Springfield",
        price=1800,
    )
    assert listing.url == "https://example.com/apt1"
    assert listing.price == 1800
    assert listing.status == ListingStatus.NEW  # default


def test_listing_is_eligible_within_budget():
    listing = Listing(url="http://x", address="x", city="Springfield", price=2000)
    assert listing.is_eligible(max_budget=2000, target_cities=["Springfield"]) is True


def test_listing_is_ineligible_over_budget():
    listing = Listing(url="http://x", address="x", city="Springfield", price=3000)
    assert listing.is_eligible(max_budget=2000, target_cities=["Springfield"]) is False


def test_listing_is_ineligible_wrong_city():
    listing = Listing(url="http://x", address="x", city="San Diego", price=1500)
    assert listing.is_eligible(max_budget=2000, target_cities=["Springfield"]) is False


def test_listing_is_55_plus_community():
    listing = Listing(
        url="http://x", address="x", city="Springfield", description="55+ senior community"
    )
    assert listing.is_55_plus_community() is True


def test_listing_from_dict():
    data = {"url": "http://x", "address": "123 St", "city": "Oakdale", "price": 1500}
    listing = Listing.from_dict(data)
    assert listing.city == "Oakdale"


def test_listing_to_dict():
    listing = Listing(url="http://x", address="x", city="Springfield", price=1800)
    d = listing.to_dict()
    assert d["price"] == 1800


def test_listing_image_urls_immutable():
    """Test that image_urls is a tuple, not list, to ensure full immutability."""
    listing = Listing(
        url="http://x",
        address="x",
        city="Springfield",
        image_urls=("img1.jpg", "img2.jpg"),
    )
    # Should be a tuple, not list
    assert isinstance(listing.image_urls, tuple)
    assert listing.image_urls == ("img1.jpg", "img2.jpg")

    # Verify tuple immutability by checking that it can't be modified
    with pytest.raises(TypeError):
        listing.image_urls[0] = "different.jpg"  # type: ignore[index]


def test_listing_from_dict_converts_list_to_tuple():
    """Test that from_dict converts image_urls list to tuple."""
    data = {
        "url": "http://x",
        "address": "123 St",
        "city": "Oakdale",
        "image_urls": ["img1.jpg", "img2.jpg", "img3.jpg"],
    }
    listing = Listing.from_dict(data)
    assert isinstance(listing.image_urls, tuple)
    assert listing.image_urls == ("img1.jpg", "img2.jpg", "img3.jpg")


def test_listing_from_dict_converts_string_to_tuple():
    """Test that from_dict converts single string image_url to tuple."""
    data = {
        "url": "http://x",
        "address": "123 St",
        "city": "Oakdale",
        "image_urls": "single_image.jpg",
    }
    listing = Listing.from_dict(data)
    assert isinstance(listing.image_urls, tuple)
    assert listing.image_urls == ("single_image.jpg",)


def test_listing_uses_domain_types():
    """Listing should accept domain types."""
    from src.domain_types import Dollars, Minutes, Score, Url

    listing = Listing(
        url=Url("http://example.com"),
        address="123 Main St",
        city="Oakdale",
        price=Dollars(1800),
        drive_time_minutes=Minutes(25),
        dog_score=Score(4),
    )

    # Types are transparent - work like primitives
    assert listing.price == 1800
    assert listing.drive_time_minutes == 25
    assert listing.dog_score == 4



@pytest.mark.unit
class TestListingModel:
    """Unit tests for ListingModel SQLAlchemy model."""

    def test_listing_model_has_listing_mode_column(self, temp_db):
        """ListingModel should have listing_mode column."""
        from sqlalchemy import text

        result = temp_db.session.execute(
            text("PRAGMA table_info(listings)")
        )
        columns = [row[1] for row in result.fetchall()]
        assert "listing_mode" in columns

    def test_listing_model_has_building_id_column(self, temp_db):
        """ListingModel should have building_id column for unit-building links."""
        from sqlalchemy import text

        result = temp_db.session.execute(
            text("PRAGMA table_info(listings)")
        )
        columns = [row[1] for row in result.fetchall()]
        assert "building_id" in columns

    def test_insert_listing_with_listing_mode(self, temp_db):
        """Should be able to insert listings with listing_mode."""
        listing = {
            "listing_id": "buy123",
            "source": "zillow",
            "listing_mode": "buy",
            "price": 500000.0,
            "address": "123 Buy St",
        }
        is_new = temp_db.insert_listing(listing)
        assert is_new is True

        listings = temp_db.get_listings()
        assert listings[0]["listing_mode"] == "buy"
