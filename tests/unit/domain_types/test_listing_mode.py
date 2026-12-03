"""Tests for ListingMode enum."""

import pytest

from src.domain_types import ListingMode


class TestListingMode:
    """Tests for ListingMode enum."""

    def test_listing_mode_values(self):
        """ListingMode should have RENT and BUY values."""
        assert ListingMode.RENT.value == "rent"
        assert ListingMode.BUY.value == "buy"

    def test_from_string_rent(self):
        """from_string should parse 'rent' correctly."""
        assert ListingMode.from_string("rent") == ListingMode.RENT
        assert ListingMode.from_string("RENT") == ListingMode.RENT
        assert ListingMode.from_string("Rent") == ListingMode.RENT

    def test_from_string_buy(self):
        """from_string should parse 'buy' and 'sale' correctly."""
        assert ListingMode.from_string("buy") == ListingMode.BUY
        assert ListingMode.from_string("sale") == ListingMode.BUY
        assert ListingMode.from_string("for_sale") == ListingMode.BUY

    def test_from_string_invalid(self):
        """from_string should raise ValueError for unknown modes."""
        with pytest.raises(ValueError, match="Unknown listing mode"):
            ListingMode.from_string("lease")

    def test_is_rental(self):
        """is_rental should return True only for RENT."""
        assert ListingMode.RENT.is_rental is True
        assert ListingMode.BUY.is_rental is False

    def test_is_purchase(self):
        """is_purchase should return True only for BUY."""
        assert ListingMode.RENT.is_purchase is False
        assert ListingMode.BUY.is_purchase is True
