"""Tests for listing eligibility filtering (shared by batch and streaming)."""

from src.pipeline.listing_helpers import filter_eligible_listings, is_listing_eligible


def test_zip_filter_overrides_city_for_neighborhood_listings():
    """target_zip_codes takes precedence over target_cities. Zillow returns
    city='San Diego' for Carmel Valley (zip 92130) — a city-name filter would
    drop those, but a zip-code filter keeps them in scope."""
    listing = {
        "city": "San Diego",
        "zip_code": "92130",
        "price": 2000000,
        "listing_mode": "buy",
    }
    assert not is_listing_eligible(
        listing, target_cities=["Carmel Valley"], max_budget=3000000
    )
    assert is_listing_eligible(
        listing,
        target_cities=["Carmel Valley"],
        max_budget=3000000,
        target_zip_codes=["92130"],
    )


def test_zip_filter_rejects_out_of_scope_zip():
    listing = {"city": "San Diego", "zip_code": "92101", "price": 2000000, "listing_mode": "buy"}
    assert not is_listing_eligible(
        listing, target_zip_codes=["92130"], max_budget=3000000
    )


def test_zip_filter_rejects_missing_zip_code():
    """A listing with no zip_code is rejected when target_zip_codes is set."""
    listing = {"city": "San Diego", "price": 2000000, "listing_mode": "buy"}
    assert not is_listing_eligible(
        listing, target_zip_codes=["92130"], max_budget=3000000
    )


def _make_listing(**overrides):
    """Create a base eligible listing, with overrides."""
    base = {
        "city": "Oakdale",
        "price": 1500,
        "listing_mode": "rent",
    }
    base.update(overrides)
    return base


class TestIsListingEligible:
    """Tests for the single-listing eligibility check."""

    def test_eligible_listing_passes(self):
        listing = _make_listing()
        assert is_listing_eligible(listing, target_cities=["Oakdale"], max_budget=2000)

    def test_wrong_city_rejected(self):
        listing = _make_listing(city="Los Angeles")
        assert not is_listing_eligible(listing, target_cities=["Oakdale"])

    def test_no_target_cities_accepts_any(self):
        listing = _make_listing(city="Anywhere")
        assert is_listing_eligible(listing, target_cities=None)

    def test_no_price_rejected(self):
        listing = _make_listing(price=None)
        assert not is_listing_eligible(listing, target_cities=["Oakdale"])

    def test_over_budget_rejected(self):
        listing = _make_listing(price=3000)
        assert not is_listing_eligible(listing, target_cities=["Oakdale"], max_budget=2000)

    def test_at_budget_accepted(self):
        listing = _make_listing(price=2000)
        assert is_listing_eligible(listing, target_cities=["Oakdale"], max_budget=2000)

    def test_below_min_sqft_rejected(self):
        listing = _make_listing(sqft=300)
        assert not is_listing_eligible(listing, target_cities=["Oakdale"], min_sqft=400)

    def test_unknown_sqft_passes(self):
        listing = _make_listing()  # no sqft key
        assert is_listing_eligible(listing, target_cities=["Oakdale"], min_sqft=400)

    def test_absurd_rental_price_rejected(self):
        listing = _make_listing(price=500000, listing_mode="rent")
        assert not is_listing_eligible(listing)

    def test_high_purchase_price_accepted(self):
        listing = _make_listing(price=500000, listing_mode="buy")
        assert is_listing_eligible(listing)

    def test_apartment_unit_rejected_when_needs_dog_space(self):
        listing = _make_listing(listing_type="unit")
        assert not is_listing_eligible(listing, needs_dog_space=True)

    def test_apartment_unit_accepted_without_dog_need(self):
        listing = _make_listing(listing_type="unit")
        assert is_listing_eligible(listing, needs_dog_space=False)

    def test_rv_space_rejected(self):
        listing = _make_listing(title="Nice RV space for rent")
        assert not is_listing_eligible(listing)

    def test_storage_unit_rejected(self):
        listing = _make_listing(description="storage unit available")
        assert not is_listing_eligible(listing)

    def test_senior_community_rejected(self):
        listing = _make_listing(description="Beautiful 55+ community")
        assert not is_listing_eligible(listing)

    def test_age_restricted_rejected(self):
        listing = _make_listing(amenities="age-restricted senior living")
        assert not is_listing_eligible(listing)

    def test_rv_space_accepted_in_buy_mode(self):
        """Buy-mode listings mentioning parking space are legitimate."""
        listing = _make_listing(listing_mode="buy", description="has parking space")
        assert is_listing_eligible(listing)


class TestFilterEligibleListings:
    """Tests that the batch filter delegates to is_listing_eligible correctly."""

    def test_filters_multiple_listings(self):
        listings = [
            _make_listing(city="Oakdale", price=1500),
            _make_listing(city="LA", price=1500),
            _make_listing(city="Oakdale", price=9999),
        ]
        result = filter_eligible_listings(
            listings, target_cities=["Oakdale"], max_budget=2000
        )
        assert len(result) == 1
        assert result[0]["city"] == "Oakdale"
        assert result[0]["price"] == 1500

    def test_empty_input(self):
        assert filter_eligible_listings([]) == []
