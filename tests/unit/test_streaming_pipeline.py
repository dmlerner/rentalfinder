"""Unit tests for streaming pipeline DB-first patterns."""

from unittest.mock import MagicMock, patch


class TestScrapeAndEnrichRereadFromDb:
    """Tests that scrape_with_db in run_streaming_scrape_and_enrich re-reads from DB."""

    def test_yields_full_db_record_not_sparse_scraper_dict(self):
        """run_streaming_scrape_and_enrich should yield DB records, not raw scraper dicts."""
        from src.pipeline.streaming_pipeline import run_streaming_scrape_and_enrich

        mock_db = MagicMock()

        sparse_listing = {
            "listing_id": "zillow_123",
            "url": "http://example.com/123",
            "address": "123 Main St",
            "city": "Oakdale",
            "price": 1500,
        }

        full_listing = {
            **sparse_listing,
            "latitude": 33.0,
            "longitude": -117.0,
            "noise_score": 45,
            "commute_times": {"work": {"minutes": 25}},
        }

        mock_db.get_listing_by_url.return_value = full_listing

        with (
            patch(
                "src.pipeline.streaming_pipeline.scrape_all_sources_stream",
                return_value=iter([sparse_listing]),
            ),
            patch(
                "src.pipeline.streaming_pipeline.enrich_listing_stream",
            ) as mock_enrich,
        ):
            mock_enrich.side_effect = lambda listing_stream, **kw: listing_stream

            stats = run_streaming_scrape_and_enrich(
                target_cities=["Oakdale"],
                max_price=2000,
                maps_api_key="fake",
                db=mock_db,
            )

        mock_db.insert_listing.assert_called_once_with(sparse_listing)
        mock_db.get_listing_by_url.assert_called_once_with("http://example.com/123")

    def test_falls_back_to_sparse_when_no_url(self):
        """When listing has no URL, should yield raw dict."""
        from src.pipeline.streaming_pipeline import run_streaming_scrape_and_enrich

        mock_db = MagicMock()

        no_url_listing = {
            "listing_id": "zillow_456",
            "address": "456 Oak Ave",
            "city": "Oakdale",
            "price": 1500,
        }

        with (
            patch(
                "src.pipeline.streaming_pipeline.scrape_all_sources_stream",
                return_value=iter([no_url_listing]),
            ),
            patch(
                "src.pipeline.streaming_pipeline.enrich_listing_stream",
            ) as mock_enrich,
        ):
            mock_enrich.side_effect = lambda listing_stream, **kw: listing_stream

            stats = run_streaming_scrape_and_enrich(
                target_cities=["Oakdale"],
                max_price=2000,
                maps_api_key="fake",
                db=mock_db,
            )

        mock_db.get_listing_by_url.assert_not_called()


class TestStreamingPipelineClearsTracker:
    """Tests that streaming pipeline clears stale tracker entries."""

    def test_streaming_pipeline_clears_enrich_tracker(self):
        """Streaming pipeline should clear enrich tracker at start."""
        from src.pipeline.streaming_pipeline import run_streaming_pipeline

        mock_db = MagicMock()
        mock_db.get_listing_by_url.return_value = None
        mock_tracker = MagicMock()
        mock_invoker = MagicMock()

        mock_config = MagicMock()
        mock_config.search_areas = ["Oakdale"]
        mock_config.budget_max = 2000
        mock_config.listing_mode = "rent"
        mock_config.min_sqft = 0
        mock_config.needs_dog_space = False

        with (
            patch(
                "src.pipeline.streaming_pipeline.scrape_all_sources_stream",
                return_value=iter([]),
            ),
            patch("src.pipeline.streaming_pipeline.enrich_listing_stream", return_value=iter([])),
            patch("src.pipeline.streaming_pipeline.run_claude_analysis_stream", return_value=iter([])),
        ):
            run_streaming_pipeline(
                user_config=mock_config,
                maps_api_key="fake",
                claude_invoker=mock_invoker,
                db=mock_db,
                tracker=mock_tracker,
            )

        mock_tracker.clear_phase.assert_any_call("enrich")


class TestStreamingPipelineFiltersBeforeClaude:
    """Tests that ineligible listings are filtered before Claude analysis."""

    def test_ineligible_listings_not_sent_to_claude(self):
        """Listings outside target cities should not reach Claude analysis."""
        from src.pipeline.streaming_pipeline import run_streaming_pipeline

        mock_db = MagicMock()
        mock_db.get_listing_by_url.return_value = None
        mock_invoker = MagicMock()

        mock_config = MagicMock()
        mock_config.search_areas = ["Oakdale"]
        mock_config.budget_max = 2000
        mock_config.listing_mode = "rent"
        mock_config.min_sqft = 0
        mock_config.needs_dog_space = False
        mock_config.sfh_only = False

        eligible = {"city": "Oakdale", "price": 1500, "listing_mode": "rent"}
        wrong_city = {"city": "Los Angeles", "price": 1500, "listing_mode": "rent"}
        over_budget = {"city": "Oakdale", "price": 5000, "listing_mode": "rent"}

        # Track what Claude analysis receives
        claude_received = []

        def mock_claude_stream(listing_stream, **kwargs):
            for listing in listing_stream:
                claude_received.append(listing)
                yield listing

        with (
            patch(
                "src.pipeline.streaming_pipeline.scrape_all_sources_stream",
                return_value=iter([]),
            ),
            patch(
                "src.pipeline.streaming_pipeline.enrich_listing_stream",
                return_value=iter([eligible, wrong_city, over_budget]),
            ),
            patch(
                "src.pipeline.streaming_pipeline.run_claude_analysis_stream",
                side_effect=mock_claude_stream,
            ),
        ):
            stats = run_streaming_pipeline(
                user_config=mock_config,
                maps_api_key="fake",
                claude_invoker=mock_invoker,
                db=mock_db,
            )

        assert len(claude_received) == 1
        assert claude_received[0]["city"] == "Oakdale"
        assert stats["filtered"] == 2

    def test_senior_community_filtered(self):
        """55+ community listings should not reach Claude analysis."""
        from src.pipeline.streaming_pipeline import run_streaming_pipeline

        mock_db = MagicMock()
        mock_db.get_listing_by_url.return_value = None
        mock_invoker = MagicMock()

        mock_config = MagicMock()
        mock_config.search_areas = ["Oakdale"]
        mock_config.budget_max = 2000
        mock_config.listing_mode = "rent"
        mock_config.min_sqft = 0
        mock_config.needs_dog_space = False
        mock_config.sfh_only = False

        senior = {
            "city": "Oakdale",
            "price": 1500,
            "listing_mode": "rent",
            "description": "Beautiful 55+ community",
        }

        claude_received = []

        def mock_claude_stream(listing_stream, **kwargs):
            for listing in listing_stream:
                claude_received.append(listing)
                yield listing

        with (
            patch(
                "src.pipeline.streaming_pipeline.scrape_all_sources_stream",
                return_value=iter([]),
            ),
            patch(
                "src.pipeline.streaming_pipeline.enrich_listing_stream",
                return_value=iter([senior]),
            ),
            patch(
                "src.pipeline.streaming_pipeline.run_claude_analysis_stream",
                side_effect=mock_claude_stream,
            ),
        ):
            stats = run_streaming_pipeline(
                user_config=mock_config,
                maps_api_key="fake",
                claude_invoker=mock_invoker,
                db=mock_db,
            )

        assert len(claude_received) == 0
        assert stats["filtered"] == 1
