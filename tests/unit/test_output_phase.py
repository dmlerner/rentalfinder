# tests/unit/test_output_phase.py
"""Tests for output phase functionality."""

from unittest.mock import MagicMock, patch

from src.freshness_checker import FreshnessResult
from src.models.analysis import ListingAnalysis
from src.models.listing import Listing
from src.pipeline.output_phase import update_sheet, verify_listing_freshness


class TestVerifyListingFreshness:
    def test_marks_expired_listings_unavailable(self):
        """Expired Craigslist listings get marked UNAVAILABLE in sheet."""
        mock_sheets = MagicMock()
        mock_sheets.read_all.return_value = [
            {"URL": "https://sandiego.craigslist.org/test/1.html", "Status": "NEW"},
            {
                "URL": "https://sandiego.craigslist.org/test/2.html",
                "Status": "AVAILABLE",
            },
        ]

        with patch(
            "src.pipeline.output.freshness.check_craigslist_freshness"
        ) as mock_check:
            # First URL expired, second active
            mock_check.side_effect = [FreshnessResult.EXPIRED, FreshnessResult.ACTIVE]

            stats = verify_listing_freshness(mock_sheets)

            assert stats["expired_count"] == 1
            assert stats["active_count"] == 1
            # Should have called update_listing for the expired one
            mock_sheets.update_listing.assert_called_once_with(
                "https://sandiego.craigslist.org/test/1.html", {"Status": "UNAVAILABLE"}
            )

    def test_skips_already_unavailable_listings(self):
        """Don't re-check listings already marked UNAVAILABLE."""
        mock_sheets = MagicMock()
        mock_sheets.read_all.return_value = [
            {
                "URL": "https://sandiego.craigslist.org/test/1.html",
                "Status": "UNAVAILABLE",
            },
        ]

        with patch(
            "src.pipeline.output.freshness.check_craigslist_freshness"
        ) as mock_check:
            stats = verify_listing_freshness(mock_sheets)

            # Should not have checked any URLs
            mock_check.assert_not_called()
            assert stats["skipped_count"] == 1


class TestUpdateSheet:
    def test_update_sheet_skips_over_budget_listings(self):
        """Listings over max_budget should be skipped and counted."""
        mock_sheets = MagicMock()
        mock_sheets.read_all.return_value = []
        mock_sheets.ensure_headers = MagicMock()

        # Create listing over max_budget ($2000)
        over_budget_listing = Listing(
            url="http://example.com/over",
            address="123 Test St",
            city="Springfield",
            price=2800,
            bedrooms=2,
        )

        listings: list[tuple[Listing, ListingAnalysis | None]] = [
            (over_budget_listing, None)
        ]

        with patch("src.pipeline.output.sheet_updater.DataQualityChecker"):
            stats = update_sheet(mock_sheets, listings, ["Springfield"], max_budget=2000)

        # Over-budget listings are skipped, not added
        assert not mock_sheets.add_listing.called
        assert stats["flagged_over_budget"] == 1

    def test_update_sheet_flags_non_target_city(self):
        """Listings outside target cities should be flagged, not silently included."""
        mock_sheets = MagicMock()
        mock_sheets.read_all.return_value = []
        mock_sheets.ensure_headers = MagicMock()

        # Create listing in non-target city
        non_target_listing = Listing(
            url="http://example.com/sd",
            address="456 Downtown Ave",
            city="San Diego",  # Not in target cities
            price=1800,
            bedrooms=2,
        )

        target_cities = ["Oakdale", "Riverton", "Fairview", "Springfield", "Lakewood"]
        listings: list[tuple[Listing, ListingAnalysis | None]] = [
            (non_target_listing, None)
        ]

        with patch("src.pipeline.output.sheet_updater.DataQualityChecker"):
            stats = update_sheet(mock_sheets, listings, target_cities, max_budget=2000)

        # Should be added but flagged
        assert mock_sheets.add_listing.called
        call_args = mock_sheets.add_listing.call_args[0][0]
        assert "NOT IN TARGET AREA" in call_args.get("Notes", "")
        assert stats["flagged_non_target_city"] == 1


class TestCalcOverall:
    """Tests for the _calc_overall function returning dict with all sub-scores."""

    def test_calc_overall_returns_dict_with_all_subscores(self):
        """_calc_overall should return dict with all scores on 0-100 scale."""
        from src.models.analysis import DogAnalysis, ListingAnalysis, ScamAnalysis
        from src.models.listing import Listing
        from src.pipeline.output_phase import _calc_overall

        listing = Listing(
            url="http://example.com",
            address="123 Main",
            city="Test",
            price=1330,  # For value calculation
            noise_score=80,
            sqft=500,
            drive_time_minutes=20,
            drive_time_oakdale=30,
            drive_time_pine_hills=40,
        )
        analysis = ListingAnalysis(
            dog=DogAnalysis(score=85, notes="fenced yard"),
            aesthetics=75,
            value_score=50,  # Note: now ignored, value comes from price vs budget
            scam=ScamAnalysis(is_scam=False),
        )

        result = _calc_overall(listing, analysis)

        # Should return a dict
        assert isinstance(result, dict)
        # Should have all expected keys
        expected_keys = {
            "overall",
            "dog",
            "commute",
            "quiet",
            "aesthetics",
            "value",
            "price",
            "size",
            "demographics",
            "schools",
        }
        assert set(result.keys()) == expected_keys
        # Individual sub-scores are now natively 1-100 (passed through)
        assert result["dog"] == 85  # Native 1-100 score
        assert result["aesthetics"] == 75  # Native 1-100 score
        # Price: algorithmic from price=1330, target=1500, max=2000
        # floor=1000, distance=500, (1330-1000)/500*100 = 66
        assert result["price"] == 66
        # Value: now from AI analysis (value_score=50 in analysis)
        assert result["value"] == 50
        # Quiet from noise_score=80 -> 80 (pass through)
        assert result["quiet"] == 80
        # Size from sqft=500 (in ideal range): 100
        assert result["size"] == 100
        # Commute: 20/60=0.33 -> 66, 30/60=0.5 -> 50, 40/60=0.67 -> 33
        # weighted: 66*0.6 + 50*0.3 + 33*0.1 = 39.6 + 15 + 3.3 = 57.9 -> 57

    def test_calc_overall_scam_returns_zero_dict(self):
        """Scam listings should get dict with all zeros."""
        from src.models.analysis import DogAnalysis, ListingAnalysis, ScamAnalysis
        from src.models.listing import Listing
        from src.pipeline.output_phase import _calc_overall

        listing = Listing(url="http://example.com", address="123 Main", city="Test")
        analysis = ListingAnalysis(
            dog=DogAnalysis(score=100, notes="fenced yard"),
            aesthetics=100,
            value_score=100,
            scam=ScamAnalysis(is_scam=True, reason="Too good to be true"),
        )

        result = _calc_overall(listing, analysis)

        assert isinstance(result, dict)
        assert result["overall"] == 0
        assert result["dog"] == 0
        assert result["commute"] == 0
        assert result["quiet"] == 0
        assert result["aesthetics"] == 0
        assert result["value"] == 0
        assert result["price"] == 0
        assert result["size"] == 0
        assert result["demographics"] == 0

    def test_calc_overall_no_analysis_uses_defaults(self):
        """When no analysis provided, use listing values or defaults."""
        from src.models.listing import Listing
        from src.pipeline.output_phase import _calc_overall

        listing = Listing(
            url="http://example.com",
            address="123 Main",
            city="Test",
            noise_score=50,
            dog_score=75,  # Native 1-100 score
            aesthetics=60,  # Native 1-100 score
        )

        result = _calc_overall(listing, None)

        assert isinstance(result, dict)
        assert result["dog"] == 75  # Passed through
        assert result["aesthetics"] == 60  # Passed through
        assert result["value"] == 50  # Default (no price)
        # Quiet from noise_score=50 -> 50 (pass through)
        assert result["quiet"] == 50

    def test_calc_overall_with_none_values(self):
        """When listing has None values, scores are None (blank in sheet)."""
        from src.models.listing import Listing
        from src.pipeline.output_phase import _calc_overall

        listing = Listing(
            url="http://example.com",
            address="123 Main",
            city="Test",
            # All None values (noise_score=None, dog_score=None, aesthetics=None, sqft=None)
        )

        result = _calc_overall(listing, None)

        assert isinstance(result, dict)
        # Missing data returns None (shows blank in sheet)
        assert result["dog"] == 50  # Legacy 1-5 None -> 50
        assert result["aesthetics"] == 50  # Legacy 1-5 None -> 50
        assert result["value"] == 50  # No price -> 50
        assert result["quiet"] is None  # No noise data
        assert result["size"] is None  # No sqft
        assert result["commute"] is None  # No drive times
        # Overall still calculated using 50 for missing scores
        # (may round to 49 due to weight normalization)
        assert result["overall"] in (49, 50)

    def test_calc_overall_weighted_score(self):
        """Overall score should be weighted sum of sub-scores using config weights."""
        from src.config.scoring import DEFAULT_CONFIG
        from src.models.analysis import DogAnalysis, ListingAnalysis, ScamAnalysis
        from src.models.listing import Listing
        from src.pipeline.output_phase import _calc_overall

        listing = Listing(
            url="http://example.com",
            address="123 Main",
            city="Test",
            price=1200,  # sweet spot, value=100
            noise_score=100,  # quiet=100
            sqft=500,  # size=100 (in ideal range)
            commute_times={"work": {"minutes": 0}, "oakdale": {"minutes": 0}},
        )
        analysis = ListingAnalysis(
            dog=DogAnalysis(score=100, notes="fenced yard"),  # Native 1-100
            aesthetics=100,  # Native 1-100
            value_score=100,  # Ignored - value comes from price vs budget
            scam=ScamAnalysis(is_scam=False),
        )

        commute_destinations = [
            {"name": "work", "address": "Test", "weight": 0.5},
            {"name": "oakdale", "address": "Test", "weight": 0.5},
        ]
        result = _calc_overall(listing, analysis, commute_destinations=commute_destinations)

        # All sub-scores are 100 except demographics (50, no data)
        cfg = DEFAULT_CONFIG.weights
        # Weights are normalized at runtime
        weight_sum = (
            cfg.dog + cfg.commute + cfg.quiet + cfg.aesthetics
            + cfg.value + cfg.size + cfg.demographics
        )
        expected = (
            100 * cfg.dog
            + 100 * cfg.commute
            + 100 * cfg.quiet
            + 100 * cfg.aesthetics
            + 100 * cfg.value
            + 100 * cfg.size
            + 50 * cfg.demographics  # No demographics data -> defaults to 50
        ) / weight_sum
        assert result["overall"] == int(expected)


class TestValueScoreColumn:
    """Tests for Value Score column in sheet output."""

    def test_update_sheet_includes_value_score_column(self):
        """Sheet output should include Value Score column."""
        from src.models.analysis import DogAnalysis, ListingAnalysis, ScamAnalysis
        from src.models.listing import Listing
        from src.pipeline.output_phase import update_sheet

        mock_sheets = MagicMock()
        mock_sheets.read_all.return_value = []
        mock_sheets.ensure_headers = MagicMock()

        listing = Listing(
            url="http://example.com/test",
            address="123 Test St",
            city="Springfield",
            price=1130,
        )
        analysis = ListingAnalysis(
            dog=DogAnalysis(score=75, notes="yard"),
            aesthetics=75,
            value_score=100,  # AI value score
            scam=ScamAnalysis(is_scam=False),
        )

        with patch("src.pipeline.output.sheet_updater.DataQualityChecker"):
            update_sheet(
                mock_sheets, [(listing, analysis)], ["Springfield"], max_budget=2000
            )

        call_args = mock_sheets.add_listing.call_args[0][0]
        # Value column now comes from AI analysis value_score
        assert "Value" in call_args
        assert call_args.get("Value") == "100"
        # Price column is algorithmic: 1130 with target=1500, floor=1000, distance=500
        # (1130 - 1000) / 500 * 100 = 26
        assert "$Score" in call_args
        assert call_args.get("$Score") == "26"

    def test_price_score_symmetric_formula(self):
        """Price score uses symmetric formula: peak at target, 0 at floor/max.

        Example budget: target=1500, max=2000, distance=500, floor=1000.
        """
        from src.pipeline.output_phase import calc_value_score

        # At target = 100
        assert calc_value_score(1500, 1500, 2000) == 100
        # At floor (1000) and below = 0
        assert calc_value_score(1000, 1500, 2000) == 0
        assert calc_value_score(800, 1500, 2000) == 0
        # At max (2000) and above = 0
        assert calc_value_score(2000, 1500, 2000) == 0
        # Midpoints = 50
        assert calc_value_score(1250, 1500, 2000) == 50  # midpoint below
        assert calc_value_score(1750, 1500, 2000) == 50  # midpoint above

    def test_update_sheet_price_score_from_price(self):
        """Price Score should be calculated from price vs budget algorithmically."""
        from src.models.listing import Listing
        from src.pipeline.output_phase import update_sheet

        mock_sheets = MagicMock()
        mock_sheets.read_all.return_value = []
        mock_sheets.ensure_headers = MagicMock()

        listing = Listing(
            url="http://example.com/test2",
            address="456 Test St",
            city="Springfield",
            price=1330,  # target=1500, floor=1000, distance=500
        )

        with patch("src.pipeline.output.sheet_updater.DataQualityChecker"):
            update_sheet(mock_sheets, [(listing, None)], ["Springfield"], max_budget=2000)

        call_args = mock_sheets.add_listing.call_args[0][0]
        # Price is algorithmic: (1330 - 1000) / 500 * 100 = 66
        assert "$Score" in call_args
        assert call_args.get("$Score") == "66"
        # Value defaults to 50 when no analysis
        assert "Value" in call_args
        assert call_args.get("Value") == "50"
