# tests/unit/test_models.py
"""Tests for immutable domain models."""

import pytest

from src.models.analysis import DogAnalysis, ListingAnalysis, ScamAnalysis
from src.models.listing import Listing


class TestListingImmutability:
    """Test that Listing is properly immutable."""

    def test_listing_is_immutable(self):
        """Listing should be frozen dataclass."""
        listing = Listing(
            url="https://example.com",
            address="123 Main St",
            city="Springfield",
            title="Test listing",
            price=1500,
        )
        with pytest.raises(AttributeError):
            listing.price = 2000  # type: ignore[misc]  # Should fail - frozen

    def test_listing_with_updated_field(self):
        """Use with_price() to create new listing with changed field."""
        listing = Listing(url="x", address="x", city="Springfield", title="t", price=1500)
        updated = listing.with_price(1600)
        assert updated.price == 1600
        assert listing.price == 1500  # Original unchanged

    def test_listing_with_details(self):
        """Use with_details() to update multiple fields."""
        listing = Listing(url="x", address="x", city="Springfield", price=1500)
        updated = listing.with_details(price=1800, bedrooms=2, sqft=900)
        assert updated.price == 1800
        assert updated.bedrooms == 2
        assert updated.sqft == 900
        assert listing.price == 1500  # Original unchanged
        assert listing.bedrooms is None


class TestDogAnalysis:
    """Tests for DogAnalysis model."""

    def test_dog_analysis_creation(self):
        """DogAnalysis should be created with required fields."""
        analysis = DogAnalysis(
            score=4, notes="Has fenced yard", has_yard=True, yard_fenced=True
        )
        assert analysis.score == 4
        assert analysis.notes == "Has fenced yard"
        assert analysis.has_yard is True
        assert analysis.yard_fenced is True

    def test_dog_analysis_defaults(self):
        """DogAnalysis should have sensible defaults."""
        analysis = DogAnalysis(score=2, notes="No yard mentioned")
        assert analysis.has_yard is False
        assert analysis.yard_fenced is False

    def test_dog_analysis_is_immutable(self):
        """DogAnalysis should be frozen."""
        analysis = DogAnalysis(score=3, notes="test")
        with pytest.raises(AttributeError):
            analysis.score = 5  # type: ignore[misc]


class TestScamAnalysis:
    """Tests for ScamAnalysis model."""

    def test_scam_analysis_creation(self):
        """ScamAnalysis should be created with required fields."""
        analysis = ScamAnalysis(is_scam=True, reason="Price too low", confidence=0.9)
        assert analysis.is_scam is True
        assert analysis.reason == "Price too low"
        assert analysis.confidence == 0.9

    def test_scam_analysis_defaults(self):
        """ScamAnalysis should have sensible defaults."""
        analysis = ScamAnalysis(is_scam=False)
        assert analysis.reason is None
        assert analysis.confidence == 0.0

    def test_scam_analysis_is_immutable(self):
        """ScamAnalysis should be frozen."""
        analysis = ScamAnalysis(is_scam=False)
        with pytest.raises(AttributeError):
            analysis.is_scam = True  # type: ignore[misc]


class TestListingAnalysis:
    """Tests for ListingAnalysis model."""

    def test_listing_analysis_creation(self):
        """ListingAnalysis should compose other analysis models."""
        dog = DogAnalysis(score=4, notes="Large yard")
        scam = ScamAnalysis(is_scam=False)
        analysis = ListingAnalysis(
            dog=dog, aesthetics=3, value_score=3, scam=scam, analyzed_by="claude"
        )

        assert analysis.dog.score == 4
        assert analysis.aesthetics == 3
        assert analysis.value_score == 3
        assert analysis.scam.is_scam is False
        assert analysis.analyzed_by == "claude"

    def test_listing_analysis_default_analyzer(self):
        """ListingAnalysis should default to claude analyzer."""
        dog = DogAnalysis(score=1, notes="No outdoor space")
        scam = ScamAnalysis(is_scam=False)
        analysis = ListingAnalysis(dog=dog, aesthetics=2, value_score=3, scam=scam)
        assert analysis.analyzed_by == "claude"

    def test_listing_analysis_is_immutable(self):
        """ListingAnalysis should be frozen."""
        dog = DogAnalysis(score=3, notes="test")
        scam = ScamAnalysis(is_scam=False)
        analysis = ListingAnalysis(dog=dog, aesthetics=3, value_score=3, scam=scam)
        with pytest.raises(AttributeError):
            analysis.aesthetics = 5  # type: ignore[misc]


def test_listing_analysis_has_value_score():
    """ListingAnalysis should have value_score field."""
    from src.models.analysis import DogAnalysis, ListingAnalysis, ScamAnalysis

    analysis = ListingAnalysis(
        dog=DogAnalysis(score=4, notes="yard"),
        aesthetics=4,
        value_score=4,
        scam=ScamAnalysis(is_scam=False),
    )
    assert analysis.value_score == 4


class TestListingMode:
    """Tests for listing_mode and buy-related fields."""

    def test_listing_has_listing_mode_field(self):
        """Listing should have listing_mode field."""
        listing = Listing(
            url="http://test.com",
            address="123 Test St",
            city="Oakdale",
            listing_mode="buy",
        )
        assert listing.listing_mode == "buy"

    def test_listing_mode_defaults_to_rent(self):
        """Listing mode should default to 'rent'."""
        listing = Listing(
            url="http://test.com",
            address="123 Test St",
            city="Oakdale",
        )
        assert listing.listing_mode == "rent"

    def test_from_dict_parses_listing_mode(self):
        """from_dict should parse listing_mode."""
        data = {
            "url": "http://test.com",
            "address": "123 Test St",
            "city": "Oakdale",
            "listing_mode": "buy",
        }
        listing = Listing.from_dict(data)
        assert listing.listing_mode == "buy"

    def test_listing_has_building_id(self):
        """Listing should have building_id for unit-building links."""
        listing = Listing(
            url="http://test.com",
            address="123 Test St",
            city="Oakdale",
            building_id=42,
        )
        assert listing.building_id == 42
