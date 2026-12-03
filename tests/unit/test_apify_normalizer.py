"""Tests for Apify data normalization."""

from src.models.raw_data import ApifyListingRaw


def test_normalize_accepts_typed_input():
    """Normalizer should accept ApifyListingRaw instead of dict."""
    from src.pipeline.apify_normalizer import normalize_from_raw

    raw = ApifyListingRaw(
        zpid="12345",
        street_address="123 Main St",
        city="Oakdale",
        state="CA",
        price=1800,
        bedrooms=2,
    )

    result = normalize_from_raw(raw)

    assert result is not None
    assert result["listing_id"] == "zillow_12345"
    assert result["address"] == "123 Main St"
    assert result["city"] == "Oakdale"
    assert result["price"] == 1800


class TestNormalizeZillowListing:
    """Tests for Zillow listing normalization."""

    def test_normalize_basic_fields(self):
        """Should extract core fields from Zillow data."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = {
            "address": {
                "streetAddress": "123 Main St",
                "city": "Oakdale",
                "state": "CA",
                "zipcode": "80001",
            },
            "price": 1800,
            "bedrooms": 2,
            "bathrooms": 1,
            "livingArea": 900,
            "zpid": "12345",
            "detailUrl": "https://zillow.com/homedetails/123-main-st/12345_zpid/",
            "imgSrc": "https://photos.zillow.com/photo1.jpg",
        }

        result = normalize_zillow_listing(raw)
        assert result is not None

        assert result["source"] == "zillow"
        assert result["listing_id"] == "zillow_12345"
        assert result["address"] == "123 Main St"
        assert result["city"] == "Oakdale"
        assert result["state"] == "CA"
        assert result["zip_code"] == "80001"
        assert result["price"] == 1800
        assert result["bedrooms"] == 2
        assert result["bathrooms"] == 1
        assert result["sqft"] == 900
        assert result["url"] == "https://zillow.com/homedetails/123-main-st/12345_zpid/"

    def test_normalize_handles_missing_fields(self):
        """Should handle missing optional fields gracefully."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = {
            "address": {"streetAddress": "456 Oak Ave", "city": "Springfield"},
            "price": 1500,
            "zpid": "67890",
        }

        result = normalize_zillow_listing(raw)
        assert result is not None

        assert result["listing_id"] == "zillow_67890"
        assert result["bedrooms"] is None
        assert result["bathrooms"] is None
        assert result["sqft"] is None

    def test_normalize_extracts_photos(self):
        """Should extract photo URLs as list."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = {
            "address": {"streetAddress": "789 Pine Rd", "city": "Riverton"},
            "price": 2000,
            "zpid": "11111",
            "photos": [
                {"url": "https://photos.zillow.com/1.jpg"},
                {"url": "https://photos.zillow.com/2.jpg"},
            ],
        }

        result = normalize_zillow_listing(raw)
        assert result is not None

        assert (
            result["image_urls"]
            == "https://photos.zillow.com/1.jpg,https://photos.zillow.com/2.jpg"
        )

    def test_normalize_relative_url_to_absolute(self):
        """Should convert relative Zillow URLs to absolute."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = {
            "address": {"streetAddress": "123 Test St", "city": "Oakdale"},
            "price": 1800,
            "zpid": "12345",
            "detailUrl": "/homedetails/123-test-st/12345_zpid/",
        }

        result = normalize_zillow_listing(raw)
        assert result is not None

        assert (
            result["url"]
            == "https://www.zillow.com/homedetails/123-test-st/12345_zpid/"
        )

    def test_normalize_detects_pets_allowed(self):
        """Should detect pets allowed from description."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = {
            "address": {"streetAddress": "100 Pet Lane", "city": "Riverton"},
            "price": 2000,
            "zpid": "22222",
            "description": "Beautiful pet friendly apartment with great views.",
        }

        result = normalize_zillow_listing(raw)
        assert result is not None

        assert result["pets_allowed"] == True

    def test_normalize_detects_no_pets(self):
        """Should detect no pets from description."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = {
            "address": {"streetAddress": "200 Quiet St", "city": "Lakewood"},
            "price": 1900,
            "zpid": "33333",
            "description": "Quiet community. No pets allowed.",
        }

        result = normalize_zillow_listing(raw)
        assert result is not None

        assert result["pets_allowed"] == False

    def test_normalize_detects_yard(self):
        """Should detect yard from description or amenities."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = {
            "address": {"streetAddress": "300 Garden Way", "city": "Springfield"},
            "price": 2100,
            "zpid": "44444",
            "description": "Private fenced backyard perfect for outdoor activities.",
        }

        result = normalize_zillow_listing(raw)
        assert result is not None

        assert result["has_yard"] == True

    def test_normalize_building_page_detection(self):
        """Should detect building pages vs individual listings."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        # Building page
        raw = {
            "address": {"streetAddress": "500 Complex Dr", "city": "Vista"},
            "price": 1800,
            "zpid": "55555",
            "detailUrl": "/apartments/vista/luxury-apartments/",
        }

        result = normalize_zillow_listing(raw)
        assert result is not None

        assert result["is_building_page"] == True

    def test_normalize_individual_listing_detection(self):
        """Should detect individual listings correctly."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        # Individual listing
        raw = {
            "address": {"streetAddress": "600 Unit Way", "city": "La Mesa"},
            "price": 1700,
            "zpid": "66666",
            "detailUrl": "/homedetails/600-unit-way/66666_zpid/",
        }

        result = normalize_zillow_listing(raw)
        assert result is not None

        assert result["is_building_page"] == False

    def test_normalize_parses_price_string(self):
        """Should parse price from string format."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = {
            "address": {"streetAddress": "700 Price St", "city": "Fairview"},
            "price": "$2,500/mo",
            "zpid": "77777",
        }

        result = normalize_zillow_listing(raw)
        assert result is not None

        assert result["price"] == 2500

    def test_normalize_handles_address_as_string(self):
        """Should handle address when it's a string instead of dict."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = {
            "address": "123 Simple St",
            "streetAddress": "123 Simple St",
            "city": "Oakdale",
            "price": 1600,
            "zpid": "88888",
        }

        result = normalize_zillow_listing(raw)
        assert result is not None

        assert result["address"] == "123 Simple St"
        assert result["city"] == "Oakdale"


def test_normalize_rental_sets_listing_mode_rent():
    """Rental listings should have listing_mode='rent'."""
    from src.pipeline.apify_normalizer import normalize_zillow_listing

    raw = {
        "zpid": "123",
        "streetAddress": "123 Test St",
        "city": "Oakdale",
        "price": 2000,
        "statusType": "FOR_RENT",
    }
    result = normalize_zillow_listing(raw)
    assert result["listing_mode"] == "rent"


def test_normalize_sale_sets_listing_mode_buy():
    """For-sale listings should have listing_mode='buy'."""
    from src.pipeline.apify_normalizer import normalize_zillow_listing

    raw = {
        "zpid": "456",
        "streetAddress": "456 Buy St",
        "city": "Oakdale",
        "price": 500000,
        "statusType": "FOR_SALE",
        "homeStatus": "FOR_SALE",
    }
    result = normalize_zillow_listing(raw)
    assert result["listing_mode"] == "buy"


def test_normalize_extracts_hoa_fees():
    """Should extract HOA fees for purchase listings."""
    from src.pipeline.apify_normalizer import normalize_zillow_listing

    raw = {
        "zpid": "789",
        "streetAddress": "789 Condo Way",
        "city": "Oakdale",
        "price": 400000,
        "statusType": "FOR_SALE",
        "monthlyHoaFee": 350,
    }
    result = normalize_zillow_listing(raw)
    assert result["hoa_fees"] == 350


def test_double_normalization_preserves_listing_mode():
    """Re-normalizing already-normalized data must NOT overwrite listing_mode.

    When cached buy listings are re-normalized, the raw Apify fields
    (statusType, homeStatus) are absent. Without this fix, _detect_listing_mode()
    defaults to 'rent', clobbering the correct 'buy' value.
    """
    from src.pipeline.apify_normalizer import normalize_zillow_listing

    # Simulate already-normalized buy listing (no raw Apify fields)
    already_normalized = {
        "source": "zillow",
        "listing_id": "zillow_999",
        "address": "100 Buy Ave",
        "city": "San Diego",
        "state": "CA",
        "zip_code": "92101",
        "price": 650000,
        "listing_mode": "buy",
        "url": "https://www.zillow.com/homedetails/100-buy-ave/999_zpid/",
        # No statusType or homeStatus — those are raw Apify fields
    }

    result = normalize_zillow_listing(already_normalized)
    assert result["listing_mode"] == "buy", (
        f"Double normalization overwrote listing_mode: expected 'buy', got '{result['listing_mode']}'"
    )


class TestSoldListingNormalization:
    """Sold listings carry sold_date / sold_price / original_list_price."""

    def _base_sold_raw(self) -> dict:
        return {
            "zpid": "12345",
            "streetAddress": "1 Foo St",
            "city": "Carmel Valley",
            "state": "CA",
            "zipcode": "92130",
            "homeStatus": "RECENTLY_SOLD",
            "detailUrl": "/homedetails/1-foo-st/12345_zpid/",
        }

    def test_detect_listing_mode_sold_from_home_status(self):
        from src.pipeline.apify_normalizer import _detect_listing_mode

        assert _detect_listing_mode({"homeStatus": "RECENTLY_SOLD"}) == "sold"

    def test_detect_listing_mode_sold_from_status_type(self):
        from src.pipeline.apify_normalizer import _detect_listing_mode

        assert _detect_listing_mode({"statusType": "RECENTLY_SOLD"}) == "sold"

    def test_normalize_sold_extracts_sold_price(self):
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = self._base_sold_raw() | {"price": 1850000}
        out = normalize_zillow_listing(raw)
        assert out["listing_mode"] == "sold"
        assert out["sold_price"] == 1850000

    def test_normalize_sold_extracts_sold_date(self):
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = self._base_sold_raw() | {"price": 1850000, "dateSold": "2026-03-15"}
        out = normalize_zillow_listing(raw)
        assert out["sold_date"] == "2026-03-15"

    def test_normalize_sold_falls_back_to_lastSoldDate(self):
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = self._base_sold_raw() | {"price": 1850000, "lastSoldDate": "2026-03-15"}
        out = normalize_zillow_listing(raw)
        assert out["sold_date"] == "2026-03-15"

    def test_normalize_sold_date_from_epoch_milliseconds(self):
        """Zillow often emits dateSold as epoch ms; normalizer must coerce to YYYY-MM-DD."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        # 1776902400000 ms = 2026-04-23 UTC (verified via datetime)
        raw = self._base_sold_raw() | {"price": 1850000, "dateSold": 1776902400000}
        out = normalize_zillow_listing(raw)
        assert out["sold_date"] == "2026-04-23"

    def test_normalize_sold_date_truncates_iso_strings(self):
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = self._base_sold_raw() | {"price": 1850000, "dateSold": "2026-03-15T10:00:00Z"}
        out = normalize_zillow_listing(raw)
        assert out["sold_date"] == "2026-03-15"

    def test_normalize_sold_captures_original_list_price(self):
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        raw = self._base_sold_raw() | {
            "price": 1850000,
            "originalListPrice": 1950000,
        }
        out = normalize_zillow_listing(raw)
        assert out["original_list_price"] == 1950000

    def test_raw_json_captures_full_payload(self):
        """Policy: never drop fetched data. Every field in the raw payload
        must be recoverable via the listing's raw_json column."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing
        import json as _json

        raw = self._base_sold_raw() | {
            "price": 1850000,
            "priceHistory": [{"date": "2026-01-01", "price": 1900000, "event": "Listed"}],
            "taxHistory": [{"year": 2024, "tax": 18500}],
            "zestimate": 1875000,
            "originalPhotos": [{"url": "https://example.com/1.jpg"}, {"url": "https://example.com/2.jpg"}],
            "parcelId": "ABC-123-456",
            "obscureField": "some-value-the-normalizer-doesnt-know-about",
        }
        out = normalize_zillow_listing(raw)
        recovered = _json.loads(out["raw_json"])
        # Every input field must survive into raw_json:
        for k, v in raw.items():
            assert k in recovered, f"raw_json dropped field {k!r}"
            assert recovered[k] == v, f"raw_json mangled field {k!r}: {recovered[k]} != {v}"

    def test_raw_json_idempotent_under_renormalization(self):
        """Re-normalizing an already-normalized listing keeps the original raw_json
        (doesn't recursively nest it)."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        once = normalize_zillow_listing(self._base_sold_raw() | {"price": 1850000})
        twice = normalize_zillow_listing(once)
        assert twice["raw_json"] == once["raw_json"]
        # And nothing in once's raw_json references a nested raw_json:
        import json as _json
        assert "raw_json" not in _json.loads(once["raw_json"])

    def test_double_normalization_preserves_sold_mode(self):
        """Re-normalizing an already-normalized sold listing keeps mode=sold."""
        from src.pipeline.apify_normalizer import normalize_zillow_listing

        already = {
            "source": "zillow",
            "listing_id": "zillow_555",
            "address": "5 Sold Ave",
            "city": "Encinitas",
            "state": "CA",
            "zip_code": "92024",
            "price": 1500000,
            "listing_mode": "sold",
            "sold_price": 1500000,
            "sold_date": "2026-02-01",
            "url": "https://www.zillow.com/homedetails/5-sold-ave/555_zpid/",
        }
        out = normalize_zillow_listing(already)
        assert out["listing_mode"] == "sold"
        assert out["sold_price"] == 1500000
        assert out["sold_date"] == "2026-02-01"
