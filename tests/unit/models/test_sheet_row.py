"""Tests for SheetRow model."""

from src.models.sheet_row import SheetRow
from src.models.listing import Listing


class TestSheetRow:
    def test_from_listing(self):
        """Should convert Listing to SheetRow."""
        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Oakdale",
            price=1800,
            bedrooms=2,
        )
        row = SheetRow.from_listing(listing)

        assert row.address == "123 Main St"
        assert row.city == "Oakdale"
        assert row.price == 1800
        assert row.url == "http://example.com"

    def test_to_dict_for_sheets(self):
        """Should convert to dict matching sheet column names."""
        row = SheetRow(
            address="456 Oak Ave",
            city="Springfield",
            price=2000,
            url="http://test.com",
        )
        d = row.to_sheet_dict()

        assert d["Address"] == "456 Oak Ave"
        assert d["City"] == "Springfield"
        assert d["$"] == 2000
        assert d["URL"] == "http://test.com"

    def test_handles_none_values(self):
        """Should handle None values gracefully."""
        row = SheetRow(
            address="789 Pine Rd",
            city="Riverton",
            url="http://x.com",
        )
        d = row.to_sheet_dict()

        assert d["Address"] == "789 Pine Rd"
        assert d["$"] == ""  # None becomes empty string for sheets
