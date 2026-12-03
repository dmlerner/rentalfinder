"""Tests for igolaizola → maxcopell format flattener."""

import pytest

# Avoid circular import
import src.pipeline.scraper_phase  # noqa: F401

from src.scrapers.zillow.igolaizola_flattener import (
    _build_zillow_detail_url,
    flatten_igolaizola_result,
)


SAMPLE_IGOLAIZOLA_RENTAL = {
    "address": {
        "city": "Oakdale",
        "state": "CA",
        "streetAddress": "(undisclosed Address)",
        "zipcode": "80001",
    },
    "bathrooms": 2,
    "bedrooms": 1,
    "daysOnZillow": 1,
    "estimates": {"rentZestimate": 1958, "zestimate": 401200},
    "groupType": "apartmentComplex",
    "hdpView": {
        "hdpUrl": "/homedetail/MobileAppHDPShopperPlatformServicePage.htm?zpid=2058449162",
        "listingStatus": "forRent",
        "price": 2050,
    },
    "listing": {
        "listingStatus": "forRent",
        "listingSubType": {},
        "marketingStatus": "active",
    },
    "livingArea": 700,
    "media": {
        "allPropertyPhotos": {
            "highResolution": [
                "https://photos.zillowstatic.com/fp/photo1.jpg",
                "https://photos.zillowstatic.com/fp/photo2.jpg",
            ]
        },
        "propertyPhotoLinks": {
            "highResolutionLink": "https://photos.zillowstatic.com/fp/photo1.jpg"
        },
    },
    "price": {"pricePerSquareFoot": 3, "value": 2050},
    "propertyType": "apartment",
    "rental": {"baseRent": 2050, "areApplicationsAccepted": True},
    "url": "https://www.zillow.com/homedetails/2058449162_zpid/",
    "zpid": 2058449162,
}


class TestFlattenIgolaizola:
    def test_price_extracted_from_nested_dict(self):
        result = flatten_igolaizola_result(SAMPLE_IGOLAIZOLA_RENTAL)
        assert result["price"] == 2050

    def test_price_int_passthrough(self):
        item = {**SAMPLE_IGOLAIZOLA_RENTAL, "price": 1800}
        result = flatten_igolaizola_result(item)
        assert result["price"] == 1800

    def test_address_fields_flattened(self):
        result = flatten_igolaizola_result(SAMPLE_IGOLAIZOLA_RENTAL)
        assert result["addressStreet"] == "(undisclosed Address)"
        assert result["addressCity"] == "Oakdale"
        assert result["addressState"] == "CA"
        assert result["addressZipcode"] == "80001"

    def test_zpid_converted_to_string(self):
        result = flatten_igolaizola_result(SAMPLE_IGOLAIZOLA_RENTAL)
        assert result["zpid"] == "2058449162"
        assert isinstance(result["zpid"], str)

    def test_status_type_mapped(self):
        result = flatten_igolaizola_result(SAMPLE_IGOLAIZOLA_RENTAL)
        assert result["statusType"] == "FOR_RENT"

    def test_status_type_for_sale(self):
        item = dict(SAMPLE_IGOLAIZOLA_RENTAL)
        item["hdpView"] = {"listingStatus": "forSale", "price": 500000}
        item["listing"] = {"listingStatus": "forSale"}
        result = flatten_igolaizola_result(item)
        assert result["statusType"] == "FOR_SALE"

    def test_photos_extracted_from_media(self):
        result = flatten_igolaizola_result(SAMPLE_IGOLAIZOLA_RENTAL)
        assert result["imgSrc"] == "https://photos.zillowstatic.com/fp/photo1.jpg"

    def test_photos_fallback_to_property_photo_link(self):
        item = dict(SAMPLE_IGOLAIZOLA_RENTAL)
        item["media"] = {
            "allPropertyPhotos": {},
            "propertyPhotoLinks": {
                "highResolutionLink": "https://photos.zillowstatic.com/fp/fallback.jpg"
            },
        }
        result = flatten_igolaizola_result(item)
        assert result["imgSrc"] == "https://photos.zillowstatic.com/fp/fallback.jpg"

    def test_detail_url_undisclosed_address(self):
        """Undisclosed address falls back to zpid-only URL."""
        result = flatten_igolaizola_result(SAMPLE_IGOLAIZOLA_RENTAL)
        assert result["detailUrl"] == "https://www.zillow.com/homedetails/2058449162_zpid/"

    def test_detail_url_with_real_address(self):
        """Real address produces URL with address slug for maxcopell."""
        item = dict(SAMPLE_IGOLAIZOLA_RENTAL)
        item["address"] = {
            "city": "San Marcos",
            "state": "CA",
            "streetAddress": "463 Caliper Way",
            "zipcode": "92078",
        }
        result = flatten_igolaizola_result(item)
        assert result["detailUrl"] == "https://www.zillow.com/homedetails/463-Caliper-Way/2058449162_zpid/"

    def test_bedrooms_bathrooms_passthrough(self):
        result = flatten_igolaizola_result(SAMPLE_IGOLAIZOLA_RENTAL)
        assert result["bedrooms"] == 1
        assert result["bathrooms"] == 2

    def test_living_area_passthrough(self):
        result = flatten_igolaizola_result(SAMPLE_IGOLAIZOLA_RENTAL)
        assert result["livingArea"] == 700

    def test_days_on_zillow_passthrough(self):
        result = flatten_igolaizola_result(SAMPLE_IGOLAIZOLA_RENTAL)
        assert result["daysOnZillow"] == 1

    def test_url_passthrough(self):
        result = flatten_igolaizola_result(SAMPLE_IGOLAIZOLA_RENTAL)
        assert result["url"] == "https://www.zillow.com/homedetails/2058449162_zpid/"

    def test_empty_media_no_crash(self):
        item = dict(SAMPLE_IGOLAIZOLA_RENTAL)
        item["media"] = {}
        result = flatten_igolaizola_result(item)
        assert result.get("imgSrc") is None

    def test_missing_address_no_crash(self):
        item = dict(SAMPLE_IGOLAIZOLA_RENTAL)
        item.pop("address", None)
        result = flatten_igolaizola_result(item)
        assert result.get("addressCity") is None
        # URL should still be built from zpid
        assert result["detailUrl"] == "https://www.zillow.com/homedetails/2058449162_zpid/"


class TestBuildZillowDetailUrl:
    def test_with_address(self):
        url = _build_zillow_detail_url(12345678, "463 Caliper Way")
        assert url == "https://www.zillow.com/homedetails/463-Caliper-Way/12345678_zpid/"

    def test_undisclosed_address(self):
        url = _build_zillow_detail_url(12345678, "(undisclosed Address)")
        assert url == "https://www.zillow.com/homedetails/12345678_zpid/"

    def test_none_address(self):
        url = _build_zillow_detail_url(12345678, None)
        assert url == "https://www.zillow.com/homedetails/12345678_zpid/"

    def test_empty_address(self):
        url = _build_zillow_detail_url(12345678, "")
        assert url == "https://www.zillow.com/homedetails/12345678_zpid/"

    def test_address_with_special_chars(self):
        url = _build_zillow_detail_url(99999, "123 N. Main St #4")
        assert url == "https://www.zillow.com/homedetails/123-N-Main-St-4/99999_zpid/"

    def test_string_zpid(self):
        url = _build_zillow_detail_url("12345678", "100 Oak Dr")
        assert url == "https://www.zillow.com/homedetails/100-Oak-Dr/12345678_zpid/"
