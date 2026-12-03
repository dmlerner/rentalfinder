"""Tests for domain types."""

import pytest

from src.domain_types import AnalysisPhaseStats, CommuteDuration, ImageUrls, ListingSource, ListingType, MonthlyRent, NoiseData, NoiseLevel, OptionalScore, PhaseStats, RatingCategory, Score1To5, SquareFeet, UtilityStatus, UtilityValue


class TestUtilityValue:
    """Tests for UtilityValue enum."""

    def test_utility_value_has_three_states(self):
        """Utility value should have exactly 3 states."""
        assert len(UtilityValue) == 3
        assert UtilityValue.INCLUDED in UtilityValue
        assert UtilityValue.TENANT_PAYS in UtilityValue
        assert UtilityValue.UNKNOWN in UtilityValue

    def test_utility_from_bool_true(self):
        """True should map to INCLUDED."""
        assert UtilityValue.from_bool(True) == UtilityValue.INCLUDED

    def test_utility_from_bool_false(self):
        """False should map to TENANT_PAYS."""
        assert UtilityValue.from_bool(False) == UtilityValue.TENANT_PAYS

    def test_utility_from_bool_none(self):
        """None should map to UNKNOWN."""
        assert UtilityValue.from_bool(None) == UtilityValue.UNKNOWN

    def test_utility_to_bool(self):
        """Enum should convert back to bool for legacy compatibility."""
        assert UtilityValue.INCLUDED.to_bool() is True
        assert UtilityValue.TENANT_PAYS.to_bool() is False
        assert UtilityValue.UNKNOWN.to_bool() is None


class TestScore1To5:
    """Tests for bounded 1-5 score type."""

    def test_valid_scores(self):
        """Scores 1-5 should be valid."""
        for i in range(1, 6):
            score = Score1To5(i)
            assert score.value == i

    def test_score_zero_invalid(self):
        """Score 0 should raise ValueError."""
        with pytest.raises(ValueError, match="must be between 1 and 5"):
            Score1To5(0)

    def test_score_six_invalid(self):
        """Score 6 should raise ValueError."""
        with pytest.raises(ValueError, match="must be between 1 and 5"):
            Score1To5(6)

    def test_score_is_immutable(self):
        """Score should be frozen."""
        score = Score1To5(3)
        with pytest.raises(AttributeError):
            score.value = 4  # type: ignore[misc]  # Intentionally testing immutability

    def test_score_comparison(self):
        """Scores should be comparable."""
        assert Score1To5(3) == Score1To5(3)
        assert Score1To5(2) < Score1To5(4)
        assert Score1To5(5) > Score1To5(1)

    def test_score_int_conversion(self):
        """Score should convert to int."""
        assert int(Score1To5(4)) == 4


class TestOptionalScore:
    """Tests for optional score wrapper."""

    def test_present_score(self):
        """Score with a value should report as present."""
        score = OptionalScore.of(4)
        assert score.is_present
        assert not score.is_absent
        assert score.value == Score1To5(4)

    def test_absent_score(self):
        """Absent score should report as absent."""
        score = OptionalScore.absent()
        assert score.is_absent
        assert not score.is_present

    def test_get_absent_raises(self):
        """Accessing value of absent score should raise."""
        score = OptionalScore.absent()
        with pytest.raises(ValueError, match="no value"):
            _ = score.value

    def test_get_or_default(self):
        """get_or should return default for absent."""
        present = OptionalScore.of(3)
        absent = OptionalScore.absent()

        assert present.get_or(Score1To5(1)) == Score1To5(3)
        assert absent.get_or(Score1To5(1)) == Score1To5(1)

    def test_from_int_or_none(self):
        """Factory should handle int | None input."""
        assert OptionalScore.from_int(4).is_present
        assert OptionalScore.from_int(None).is_absent


class TestRatingCategory:
    """Tests for user rating categories."""

    def test_rating_categories_exist(self):
        """Should have standard rating categories."""
        assert RatingCategory.FAVORITE is not None
        assert RatingCategory.INTERESTED is not None
        assert RatingCategory.MAYBE is not None
        assert RatingCategory.NOT_INTERESTED is not None
        assert RatingCategory.CONTACTED is not None
        assert RatingCategory.APPLIED is not None

    def test_from_string_valid(self):
        """Should parse valid strings case-insensitively."""
        assert RatingCategory.from_string("favorite") == RatingCategory.FAVORITE
        assert RatingCategory.from_string("INTERESTED") == RatingCategory.INTERESTED
        assert RatingCategory.from_string("Maybe") == RatingCategory.MAYBE

    def test_from_string_invalid(self):
        """Invalid string should raise ValueError."""
        with pytest.raises(ValueError, match="Unknown rating"):
            RatingCategory.from_string("garbage")

    def test_display_name(self):
        """Each rating should have a display name."""
        assert RatingCategory.FAVORITE.display_name == "Favorite"
        assert RatingCategory.NOT_INTERESTED.display_name == "Not Interested"


class TestListingSource:
    """Tests for listing source enum."""

    def test_sources_exist(self):
        """Should have known listing sources."""
        assert ListingSource.ZILLOW is not None
        assert ListingSource.CRAIGSLIST is not None
        assert ListingSource.APARTMENTS_COM is not None

    def test_from_url(self):
        """Should detect source from URL."""
        assert ListingSource.from_url("https://www.zillow.com/homedetails/123") == ListingSource.ZILLOW
        assert ListingSource.from_url("https://sandiego.craigslist.org/apa/123") == ListingSource.CRAIGSLIST
        assert ListingSource.from_url("https://www.apartments.com/foo/bar") == ListingSource.APARTMENTS_COM

    def test_from_url_unknown(self):
        """Unknown URL should raise or return UNKNOWN."""
        with pytest.raises(ValueError, match="Unknown source"):
            ListingSource.from_url("https://random-site.com/listing")


class TestNoiseLevel:
    """Tests for noise level enum."""

    def test_noise_levels_exist(self):
        """Should have HowLoud noise levels."""
        assert NoiseLevel.VERY_QUIET is not None
        assert NoiseLevel.QUIET is not None
        assert NoiseLevel.MODERATE is not None
        assert NoiseLevel.NOISY is not None
        assert NoiseLevel.VERY_NOISY is not None

    def test_from_string(self):
        """Should parse HowLoud level strings."""
        assert NoiseLevel.from_string("very quiet") == NoiseLevel.VERY_QUIET
        assert NoiseLevel.from_string("Quiet") == NoiseLevel.QUIET
        assert NoiseLevel.from_string("NOISY") == NoiseLevel.NOISY

    def test_is_acceptable(self):
        """Should filter acceptable noise levels."""
        assert NoiseLevel.VERY_QUIET.is_acceptable(prefer_quiet=True)
        assert NoiseLevel.QUIET.is_acceptable(prefer_quiet=True)
        assert not NoiseLevel.VERY_NOISY.is_acceptable(prefer_quiet=True)
        # Less strict if quiet not preferred
        assert NoiseLevel.MODERATE.is_acceptable(prefer_quiet=False)


class TestListingType:
    """Tests for listing type enum."""

    def test_listing_types_exist(self):
        """Should have known listing types."""
        assert ListingType.LISTING is not None
        assert ListingType.UNIT is not None
        assert ListingType.BUILDING is not None

    def test_is_single_unit(self):
        """Should identify single-unit listings."""
        assert ListingType.LISTING.is_single_unit
        assert ListingType.UNIT.is_single_unit
        assert not ListingType.BUILDING.is_single_unit


class TestUtilityStatusUpdated:
    """Tests for updated UtilityStatus using UtilityValue."""

    def test_default_is_unknown(self):
        """Default utility status should be UNKNOWN."""
        status = UtilityStatus()
        assert status.water == UtilityValue.UNKNOWN
        assert status.trash == UtilityValue.UNKNOWN

    def test_explicit_values(self):
        """Should accept explicit UtilityValue."""
        status = UtilityStatus(
            water=UtilityValue.INCLUDED,
            trash=UtilityValue.TENANT_PAYS,
        )
        assert status.water == UtilityValue.INCLUDED
        assert status.trash == UtilityValue.TENANT_PAYS

    def test_count_included(self):
        """Should count included utilities."""
        status = UtilityStatus(
            water=UtilityValue.INCLUDED,
            trash=UtilityValue.INCLUDED,
            gas=UtilityValue.TENANT_PAYS,
            electric=UtilityValue.UNKNOWN,
        )
        assert status.count_included == 2

    def test_from_bools(self):
        """Factory for legacy bool values."""
        status = UtilityStatus.from_bools(
            water=True,
            trash=False,
            gas=None,
        )
        assert status.water == UtilityValue.INCLUDED
        assert status.trash == UtilityValue.TENANT_PAYS
        assert status.gas == UtilityValue.UNKNOWN


class TestPhaseStats:
    """Tests for phase statistics TypedDict."""

    def test_phase_stats_structure(self):
        """Should accept proper structure."""
        stats: PhaseStats = {
            "processed": 10,
            "skipped": 2,
            "errors": ["error 1"],
            "api_calls": 5,
        }
        assert stats["processed"] == 10
        assert stats["skipped"] == 2
        assert stats["errors"] == ["error 1"]
        assert stats["api_calls"] == 5


class TestAnalysisPhaseStats:
    """Tests for analysis phase statistics."""

    def test_analysis_stats_structure(self):
        """Should require analysis-specific fields."""
        stats: AnalysisPhaseStats = {
            "analyzed": 10,
            "scams_detected": 1,
            "errors": [],
            "skipped": 3,
            "api_calls": 10,
        }
        assert stats["analyzed"] == 10
        assert stats["scams_detected"] == 1


class TestNoiseDataUpdated:
    """Tests for updated NoiseData using enums."""

    def test_noise_data_with_level(self):
        """Should accept NoiseLevel enum."""
        data = NoiseData(
            score=OptionalScore.of(3),
            level=NoiseLevel.QUIET,
            traffic_score=OptionalScore.of(2),
        )
        assert data.level == NoiseLevel.QUIET
        assert data.score.value == Score1To5(3)

    def test_from_raw(self):
        """Factory for raw API values."""
        data = NoiseData.from_raw(
            score=72,
            level="quiet",
            traffic_score=45,
        )
        # API returns 0-100, we convert to 1-5
        assert data.score.is_present
        assert data.level == NoiseLevel.QUIET


class TestMonthlyRent:
    """Tests for monthly rent value type."""

    def test_valid_rent(self):
        """Should accept valid rent amounts."""
        rent = MonthlyRent(1500)
        assert rent.amount == 1500

    def test_negative_invalid(self):
        """Should reject negative rent."""
        with pytest.raises(ValueError, match="cannot be negative"):
            MonthlyRent(-100)

    def test_format_display(self):
        """Should format for display."""
        rent = MonthlyRent(1500)
        assert str(rent) == "$1,500"
        assert rent.display == "$1,500/mo"

    def test_within_budget(self):
        """Should check budget constraints."""
        rent = MonthlyRent(1500)
        assert rent.within_budget(target=1600, max_budget=1800)
        assert rent.within_budget(target=1400, max_budget=1500)
        assert not rent.within_budget(target=1200, max_budget=1400)

    def test_comparison(self):
        """Should support comparison."""
        assert MonthlyRent(1500) < MonthlyRent(1600)
        assert MonthlyRent(1500) == MonthlyRent(1500)


class TestSquareFeet:
    """Tests for square footage value type."""

    def test_valid_sqft(self):
        """Should accept valid sqft."""
        sqft = SquareFeet(750)
        assert sqft.value == 750

    def test_negative_invalid(self):
        """Should reject negative sqft."""
        with pytest.raises(ValueError, match="cannot be negative"):
            SquareFeet(-100)

    def test_zero_valid(self):
        """Zero sqft is valid (studio might not list)."""
        sqft = SquareFeet(0)
        assert sqft.value == 0

    def test_in_range(self):
        """Should check if in desired range."""
        sqft = SquareFeet(600)
        assert sqft.in_range(min_sqft=400, max_sqft=800)
        assert not sqft.in_range(min_sqft=700, max_sqft=900)
        # No max
        assert sqft.in_range(min_sqft=400, max_sqft=0)

    def test_display(self):
        """Should format for display."""
        sqft = SquareFeet(1200)
        assert str(sqft) == "1,200 sqft"

    def test_comparison(self):
        """Should support comparison."""
        assert SquareFeet(600) < SquareFeet(800)
        assert SquareFeet(750) == SquareFeet(750)
        assert SquareFeet(1000) > SquareFeet(500)

    def test_is_immutable(self):
        """SquareFeet should be frozen."""
        sqft = SquareFeet(600)
        with pytest.raises(AttributeError):
            sqft.value = 700  # type: ignore[misc]  # Intentionally testing immutability


class TestCommuteDuration:
    """Tests for commute duration value type."""

    def test_valid_duration(self):
        """Should accept valid duration."""
        dur = CommuteDuration(45.5)
        assert dur.minutes == 45.5

    def test_negative_invalid(self):
        """Should reject negative duration."""
        with pytest.raises(ValueError, match="cannot be negative"):
            CommuteDuration(-10)

    def test_display_under_hour(self):
        """Should display minutes for short commutes."""
        dur = CommuteDuration(45)
        assert dur.display == "45 min"

    def test_display_over_hour(self):
        """Should display hours and minutes for long commutes."""
        dur = CommuteDuration(90)
        assert dur.display == "1h 30m"

    def test_is_acceptable(self):
        """Should check max commute threshold."""
        dur = CommuteDuration(45)
        assert dur.is_acceptable(max_minutes=60)
        assert not dur.is_acceptable(max_minutes=30)


class TestImageUrls:
    """Tests for image URL collection type."""

    def test_from_list(self):
        """Should create from list."""
        urls = ImageUrls.from_list(["http://a.com/1.jpg", "http://a.com/2.jpg"])
        assert len(urls) == 2
        assert urls[0] == "http://a.com/1.jpg"

    def test_from_comma_string(self):
        """Should parse comma-separated string."""
        urls = ImageUrls.from_string("http://a.com/1.jpg, http://a.com/2.jpg")
        assert len(urls) == 2

    def test_from_empty(self):
        """Empty input should create empty collection."""
        assert len(ImageUrls.from_list([])) == 0
        assert len(ImageUrls.from_list(None)) == 0
        assert len(ImageUrls.from_string("")) == 0
        assert len(ImageUrls.from_string(None)) == 0

    def test_to_comma_string(self):
        """Should serialize to comma-separated string."""
        urls = ImageUrls.from_list(["http://a.com/1.jpg", "http://a.com/2.jpg"])
        assert urls.to_string() == "http://a.com/1.jpg,http://a.com/2.jpg"

    def test_is_empty(self):
        """Should report emptiness."""
        assert ImageUrls.from_list([]).is_empty
        assert not ImageUrls.from_list(["http://a.com/1.jpg"]).is_empty

    def test_first(self):
        """Should get first URL."""
        urls = ImageUrls.from_list(["http://a.com/1.jpg", "http://a.com/2.jpg"])
        assert urls.first == "http://a.com/1.jpg"

    def test_first_empty_raises(self):
        """Getting first from empty should raise."""
        with pytest.raises(ValueError, match="no images"):
            _ = ImageUrls.from_list([]).first

    def test_iteration(self):
        """Should support iteration."""
        urls = ImageUrls.from_list(["http://a.com/1.jpg", "http://a.com/2.jpg"])
        result = list(urls)
        assert result == ["http://a.com/1.jpg", "http://a.com/2.jpg"]
