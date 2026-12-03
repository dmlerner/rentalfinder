# tests/unit/test_enrich_phase.py
"""Unit tests for the enrich phase with PhaseTracker integration."""

from unittest.mock import MagicMock, patch


class TestEnrichWithTracker:
    """Tests for enrich_listings function with PhaseTracker integration."""

    def test_enrich_skips_completed_listings(self):
        """Should skip enrichment for listings already marked complete in tracker."""
        from src.pipeline.enrich_phase import enrich_listings

        # Create mock objects
        mock_db = MagicMock()
        mock_tracker = MagicMock()

        # Mock listing that is already complete
        listing = {
            "listing_id": "listing_123",
            "city": "Oakdale",
            "address": "123 Main St",
            "latitude": None,
            "longitude": None,
            "drive_time_minutes": None,
        }
        mock_db.get_listings.return_value = [listing]

        # Tracker says this listing is already enriched
        mock_tracker.is_complete.return_value = True

        with (
            patch("src.pipeline.enrich_phase.GoogleMapsGeocoder"),
            patch("src.pipeline.enrich_phase.HowLoudClient"),
        ):
            result = enrich_listings(
                mock_db,
                target_cities=["Oakdale"],
                maps_api_key="fake_key",
                tracker=mock_tracker,
            )

        # Should have checked if listing was complete
        mock_tracker.is_complete.assert_called_with("listing_123", "enrich")
        # Result should indicate skipped (stats tuple now has 5 elements)
        geocoded, noise, commutes, errors, stats = result
        assert stats["skipped"] == 1
        assert stats["enriched"] == 0

    def test_enrich_processes_incomplete_listings(self):
        """Should process listings not marked complete in tracker."""
        from src.pipeline.enrich_phase import enrich_listings

        # Create mock objects
        mock_db = MagicMock()
        mock_tracker = MagicMock()

        # Mock listing that needs enrichment
        listing = {
            "listing_id": "listing_456",
            "city": "Oakdale",
            "address": "456 Oak Ave",
            "latitude": None,
            "longitude": None,
            "drive_time_minutes": None,
        }
        mock_db.get_listings.return_value = [listing]

        # Tracker says this listing is NOT complete
        mock_tracker.is_complete.return_value = False

        with (
            patch(
                "src.pipeline.enrich_phase.GoogleMapsGeocoder"
            ) as mock_geocoder_class,
            patch("src.pipeline.enrich_phase.HowLoudClient"),
            patch("src.pipeline.enrich_phase._geocode_listing") as mock_geocode,
            patch("src.pipeline.enrich_phase._needs_noise_score") as mock_needs_noise,
            patch(
                "src.pipeline.enrich_phase._needs_commute_calculation"
            ) as mock_needs_commute,
        ):
            # Simulate geocoding succeeds but no noise/commute needed
            mock_geocode.return_value = True
            mock_needs_noise.return_value = False
            mock_needs_commute.return_value = False

            result = enrich_listings(
                mock_db,
                target_cities=["Oakdale"],
                maps_api_key="fake_key",
                tracker=mock_tracker,
            )

        # Should mark as complete after processing
        mock_tracker.mark_complete.assert_called_with("listing_456", "enrich")
        # Should have enriched, not skipped
        geocoded, noise, commutes, errors, stats = result
        assert stats["enriched"] == 1
        assert stats["skipped"] == 0

    def test_enrich_works_without_tracker(self):
        """Should work normally when no tracker is provided (backward compatible)."""
        from src.pipeline.enrich_phase import enrich_listings

        mock_db = MagicMock()
        listing = {
            "listing_id": "listing_789",
            "city": "Oakdale",
            "address": "789 Pine Rd",
            "latitude": 33.0,
            "longitude": -117.0,
            "drive_time_minutes": 25,
            "drive_time_oakdale": 10,
            "drive_time_pine_hills": 15,
        }
        mock_db.get_listings.return_value = [listing]

        with (
            patch("src.pipeline.enrich_phase.GoogleMapsGeocoder"),
            patch("src.pipeline.enrich_phase.HowLoudClient"),
        ):
            # No tracker provided - should not raise
            result = enrich_listings(
                mock_db, target_cities=["Oakdale"], maps_api_key="fake_key"
            )

        # Should return something without error
        assert result is not None

    def test_enrich_mixed_complete_and_incomplete(self):
        """Should skip complete listings and process incomplete ones."""
        from src.pipeline.enrich_phase import enrich_listings

        mock_db = MagicMock()
        mock_tracker = MagicMock()

        # Two listings - one complete, one not
        listing1 = {
            "listing_id": "complete_one",
            "city": "Oakdale",
            "address": "111 First St",
            "latitude": None,
            "longitude": None,
            "drive_time_minutes": None,
        }
        listing2 = {
            "listing_id": "incomplete_one",
            "city": "Oakdale",
            "address": "222 Second St",
            "latitude": None,
            "longitude": None,
            "drive_time_minutes": None,
        }
        mock_db.get_listings.return_value = [listing1, listing2]

        # First is complete, second is not
        mock_tracker.is_complete.side_effect = lambda lid, phase: lid == "complete_one"

        with (
            patch("src.pipeline.enrich_phase.GoogleMapsGeocoder"),
            patch("src.pipeline.enrich_phase.HowLoudClient"),
            patch("src.pipeline.enrich_phase._geocode_listing") as mock_geocode,
            patch("src.pipeline.enrich_phase._needs_noise_score") as mock_needs_noise,
            patch(
                "src.pipeline.enrich_phase._needs_commute_calculation"
            ) as mock_needs_commute,
        ):
            mock_geocode.return_value = True
            mock_needs_noise.return_value = False
            mock_needs_commute.return_value = False

            result = enrich_listings(
                mock_db,
                target_cities=["Oakdale"],
                maps_api_key="fake_key",
                tracker=mock_tracker,
            )

        # Should have called is_complete for both
        assert mock_tracker.is_complete.call_count == 2
        # Should have called mark_complete only for the incomplete one
        mock_tracker.mark_complete.assert_called_once_with("incomplete_one", "enrich")

        geocoded, noise, commutes, errors, stats = result
        assert stats["skipped"] == 1
        assert stats["enriched"] == 1


class TestEnrichStreamNonTargetCity:
    """Tests that enrich stream yields (not drops) listings outside target cities."""

    def test_non_target_city_listing_still_yielded(self):
        """Listings not in target cities should be yielded, not dropped."""
        from src.pipeline.enrich_phase import enrich_listing_stream

        listing = {
            "listing_id": "off_target_1",
            "city": "Timbuktu",
            "address": "1 Nowhere Rd",
            "latitude": 33.0,
            "longitude": -117.0,
        }

        with (
            patch("src.pipeline.enrich_phase.GoogleMapsGeocoder"),
            patch("src.pipeline.enrich_phase.HowLoudClient"),
            patch("src.pipeline.enrich_phase.get_all_target_cities", return_value={"Oakdale"}),
            patch("src.pipeline.enrich_phase.get_config"),
        ):
            results = list(enrich_listing_stream(
                listing_stream=iter([listing]),
                maps_api_key="fake_key",
            ))

        assert len(results) == 1
        assert results[0]["listing_id"] == "off_target_1"


class TestEnrichStreamPartialSave:
    """Tests that partial enrichment is saved to DB even if later steps fail."""

    def test_geocode_saved_even_if_noise_fails(self):
        """If geocoding succeeds but noise fetch raises, geocoded data should still be in DB."""
        from src.pipeline.enrich_phase import enrich_listing_stream

        mock_db = MagicMock()

        listing = {
            "listing_id": "partial_1",
            "city": "Oakdale",
            "address": "1 Test St",
            "latitude": None,
            "longitude": None,
        }

        with (
            patch("src.pipeline.enrich_phase.GoogleMapsGeocoder"),
            patch("src.pipeline.enrich_phase.HowLoudClient"),
            patch("src.pipeline.enrich_phase.get_all_target_cities", return_value={"Oakdale"}),
            patch("src.pipeline.enrich_phase.get_config"),
            patch("src.pipeline.enrich_phase._geocode_listing") as mock_geo,
            patch("src.pipeline.enrich_phase._needs_noise_score", return_value=True),
            patch("src.pipeline.enrich_phase._fetch_noise_score", side_effect=RuntimeError("API down")),
            patch("src.pipeline.enrich_phase._needs_commute_calculation", return_value=False),
        ):
            mock_geo.side_effect = lambda l, g: (
                l.update({"latitude": 33.0, "longitude": -117.0}) or True
            )

            results = list(enrich_listing_stream(
                listing_stream=iter([listing]),
                maps_api_key="fake_key",
                db=mock_db,
            ))

        # DB should have been called with the geocoded data before the noise failure
        assert mock_db.insert_listing.called
        # The first call should have the geocoded listing
        first_call_listing = mock_db.insert_listing.call_args_list[0][0][0]
        assert first_call_listing["latitude"] == 33.0
        assert first_call_listing["longitude"] == -117.0


class TestNeedsCommuteForNewDestinations:
    """Tests that commute recalculation is triggered for new destinations."""

    def test_needs_commute_when_destination_missing(self):
        """Should need commute calculation if a destination is missing from commute_times."""
        from src.pipeline.enrich_phase import _needs_commute_calculation

        listing = {
            "latitude": 33.0,
            "longitude": -117.0,
            "commute_times": {"work": {"minutes": 25}},
        }
        all_destinations = [
            {"name": "work", "coords": (32.7, -117.1)},
            {"name": "wisdom", "coords": (39.0, -104.9)},
        ]

        assert _needs_commute_calculation(listing, all_destinations) is True

    def test_no_commute_when_all_destinations_present(self):
        """Should not need recalculation if all destinations are present."""
        from src.pipeline.enrich_phase import _needs_commute_calculation

        listing = {
            "latitude": 33.0,
            "longitude": -117.0,
            "commute_times": {"work": {"minutes": 25}, "wisdom": {"minutes": 15}},
        }
        all_destinations = [
            {"name": "work", "coords": (32.7, -117.1)},
            {"name": "wisdom", "coords": (39.0, -104.9)},
        ]

        assert _needs_commute_calculation(listing, all_destinations) is False

    def test_needs_commute_when_no_commute_times(self):
        """Should need calculation if commute_times is empty/missing."""
        from src.pipeline.enrich_phase import _needs_commute_calculation

        listing = {"latitude": 33.0, "longitude": -117.0}
        all_destinations = [{"name": "work", "coords": (32.7, -117.1)}]

        assert _needs_commute_calculation(listing, all_destinations) is True

    def test_no_commute_without_coords(self):
        """Should not need calculation if listing has no coordinates."""
        from src.pipeline.enrich_phase import _needs_commute_calculation

        listing = {"latitude": None, "longitude": None}
        all_destinations = [{"name": "work", "coords": (32.7, -117.1)}]

        assert _needs_commute_calculation(listing, all_destinations) is False