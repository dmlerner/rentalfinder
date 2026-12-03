"""Tests for weekly_pipeline module."""

from src.weekly_pipeline import _get_listing_folder_name


class TestGetListingFolderName:
    """Tests for _get_listing_folder_name helper function."""

    def test_craigslist_url_extracts_posting_id(self):
        """Craigslist URLs should use the posting ID."""
        listing = {
            "url": "https://sandiego.craigslist.org/esd/apa/d/el-cajon-bedroom-duplex/7908580706.html"
        }
        assert _get_listing_folder_name(listing) == "cl_7908580706"

    def test_craigslist_url_different_region(self):
        """Craigslist URLs from different regions should work."""
        listing = {
            "url": "https://sfbay.craigslist.org/ssd/apa/d/title/1234567890.html"
        }
        assert _get_listing_folder_name(listing) == "cl_1234567890"

    def test_apartments_com_url_uses_hash(self):
        """Non-Craigslist URLs should use a hash."""
        listing = {
            "url": "https://www.apartments.com/backhouse-1234-main-st-el-cajon-ca/abc123/"
        }
        result = _get_listing_folder_name(listing)
        assert result.startswith("listing_")
        assert len(result) == len("listing_") + 12  # 12-char hash

    def test_same_url_gives_same_hash(self):
        """Same URL should always produce the same folder name."""
        listing = {"url": "https://example.com/listing/123"}
        result1 = _get_listing_folder_name(listing)
        result2 = _get_listing_folder_name(listing)
        assert result1 == result2

    def test_different_urls_give_different_hashes(self):
        """Different URLs should produce different folder names."""
        listing1 = {"url": "https://example.com/listing/123"}
        listing2 = {"url": "https://example.com/listing/456"}
        assert _get_listing_folder_name(listing1) != _get_listing_folder_name(listing2)

    def test_no_url_falls_back_to_address(self):
        """Listings without URLs should use address."""
        listing = {"address": "123 Main St"}
        assert _get_listing_folder_name(listing) == "123 Main St"

    def test_no_url_address_with_slash(self):
        """Address with slashes should have them replaced."""
        listing = {"address": "123 Main St / Unit A"}
        assert _get_listing_folder_name(listing) == "123 Main St _ Unit A"

    def test_no_url_no_address_uses_unknown(self):
        """Listings without URL or address should use 'unknown'."""
        listing = {}
        assert _get_listing_folder_name(listing) == "unknown"
