"""Tests for raw data models."""

from src.models.raw_data import ApifyListingRaw, ClaudeAnalysisResponse, HowLoudResponse


class TestApifyListingRaw:
    def test_from_zillow_search_result(self):
        """Should parse minimal Zillow search result."""
        raw = {
            "zpid": "12345",
            "address": {"streetAddress": "123 Main St", "city": "Oakdale"},
            "price": 1800,
        }
        listing = ApifyListingRaw.from_zillow(raw)

        assert listing.zpid == "12345"
        assert listing.street_address == "123 Main St"
        assert listing.city == "Oakdale"
        assert listing.price == 1800

    def test_from_zillow_with_nested_address(self):
        """Should handle nested address dict."""
        raw = {
            "zpid": "67890",
            "address": {
                "streetAddress": "456 Oak Ave",
                "city": "Springfield",
                "state": "CA",
                "zipcode": "80004",
            },
            "price": 2000,
            "bedrooms": 2,
            "bathrooms": 1.5,
            "livingArea": 900,
        }
        listing = ApifyListingRaw.from_zillow(raw)

        assert listing.street_address == "456 Oak Ave"
        assert listing.city == "Springfield"
        assert listing.state == "CA"
        assert listing.zip_code == "80004"
        assert listing.bedrooms == 2
        assert listing.bathrooms == 1.5
        assert listing.sqft == 900

    def test_from_zillow_handles_missing_optional_fields(self):
        """Should set None for missing optional fields."""
        raw = {"zpid": "99999"}
        listing = ApifyListingRaw.from_zillow(raw)

        assert listing.zpid == "99999"
        assert listing.price is None
        assert listing.bedrooms is None
        assert listing.description is None


class TestHowLoudResponse:
    def test_from_api_response(self):
        """Should parse HowLoud API response."""
        raw = {
            "result": [{"score": 85, "scoretext": "Active"}],
        }
        response = HowLoudResponse.from_api(raw)

        assert response.score == 85
        assert response.level == "Active"

    def test_from_api_with_traffic(self):
        """Should parse traffic score when available."""
        raw = {
            "result": [
                {"score": 70, "scoretext": "Moderate"},
            ],
            "trafficScore": 55,
        }
        response = HowLoudResponse.from_api(raw)

        assert response.score == 70
        assert response.traffic_score == 55

    def test_from_api_handles_empty_result(self):
        """Should return None values for empty response."""
        raw = {"result": []}
        response = HowLoudResponse.from_api(raw)

        assert response.score is None
        assert response.level is None


class TestClaudeAnalysisResponse:
    def test_from_json_response(self):
        """Should parse Claude's JSON analysis response."""
        raw = {
            "dog_score": 4,
            "dog_notes": "Has fenced yard",
            "aesthetics": 3,
            "value_score": 4,
            "is_scam": False,
        }
        response = ClaudeAnalysisResponse.from_json(raw)

        assert response.dog_score == 4
        assert response.dog_notes == "Has fenced yard"
        assert response.aesthetics == 3
        assert response.value_score == 4
        assert response.is_scam is False

    def test_from_json_with_scam_detected(self):
        """Should capture scam reason when detected."""
        raw = {
            "dog_score": 1,
            "aesthetics": 2,
            "is_scam": True,
            "scam_reason": "Price too low for location",
        }
        response = ClaudeAnalysisResponse.from_json(raw)

        assert response.is_scam is True
        assert response.scam_reason == "Price too low for location"

    def test_from_json_handles_missing_fields(self):
        """Should use defaults for missing fields."""
        raw = {"dog_score": 3}
        response = ClaudeAnalysisResponse.from_json(raw)

        assert response.dog_score == 3
        assert response.aesthetics is None
        assert response.is_scam is False  # Default to not scam
