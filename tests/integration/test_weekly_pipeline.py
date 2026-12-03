# tests/integration/test_weekly_pipeline.py
"""Integration test for weekly pipeline.

Exercises the streaming pipeline composition with mocked leaf-level API calls.
The generator chain (scrape -> enrich -> claude analysis) runs for real,
only the actual HTTP/API calls are mocked.
"""

from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from src.data_quality import DataQualityError


def _make_fake_raw_zillow_listing():
    """Fake Zillow Apify listing in the format normalize_zillow_listing expects."""
    return {
        "zpid": "12345",
        "detailUrl": "/homedetails/123-Test-St/12345_zpid/",
        "streetAddress": "123 Test St",
        "city": "Springfield",
        "state": "CA",
        "zipcode": "80004",
        "price": 1800,
        "bedrooms": 2,
        "bathrooms": 1,
        "livingArea": 900,
        "latitude": 39.8,
        "longitude": -104.9,
        "description": "Beautiful 2BR apartment with fenced yard. Pet friendly.",
        "photos": ["http://example.com/img1.jpg"],
    }


def _make_mock_analysis():
    """Mock ListingAnalysis return from analyze_listing_with_claude."""
    analysis = Mock()
    analysis.dog.score = 4
    analysis.dog.notes = "Has small fenced yard"
    analysis.aesthetics = 3
    analysis.scam.is_scam = False
    analysis.scam.reason = None
    return analysis


@pytest.fixture
def mock_pipeline_init(tmp_path):
    """Mock all WeeklyPipeline.__init__ dependencies.

    Handles config reading, external service constructors, infrastructure,
    and the Google Maps API key file read.
    """
    key_file = tmp_path / "fake_maps_key.txt"
    key_file.write_text("fake-api-key")

    mock_config = Mock()
    mock_config.google_maps_key_path = str(key_file)
    mock_config.google_credentials_path = "fake-creds.json"
    mock_config.sheet_id = "fake-sheet-id"
    mock_config.drive_folder_id = "fake-folder-id"
    mock_config.howloud_api_key = "fake-howloud-key"

    mock_user_cfg = Mock()
    mock_user_cfg.sheet_id = "fake-sheet-id"
    mock_user_cfg.sheet_name = "Listings"
    mock_user_cfg.search_areas = ["Springfield", "Oakdale"]
    mock_user_cfg.budget_max = 2000
    mock_user_cfg.budget_target = 1500
    mock_user_cfg.min_sqft = 400
    mock_user_cfg.max_sqft = 1500
    mock_user_cfg.sheet_hidden_columns = []
    mock_user_cfg.scoring_weights = {}
    mock_user_cfg.commute_weights = {}
    mock_user_cfg.demographics_weights = {}
    # Listing mode flows into scrape_all_sources_stream; defaulting to
    # "rent" keeps the pipeline on the test's primary path (mock Zillow
    # actor outputs an active rental).
    mock_user_cfg.listing_mode = "rent"
    mock_user_cfg.include_sold_comps = False
    mock_user_cfg.sold_lookback = "3m"
    # Eligibility filters — explicit False so the auto-Mock truthy
    # values don't filter the synthetic listing out. The synthetic
    # raw normalizes to title='Zillow Listing' (not SINGLE_FAMILY) and
    # listing_type=None (not 'unit'), so sfh_only=True or
    # needs_dog_space=True would reject it before Claude.
    mock_user_cfg.sfh_only = False
    mock_user_cfg.needs_dog_space = False
    mock_user_cfg.commute_destinations = [
        {"name": "work", "address": "Springfield, CA", "weight": 1.0},
    ]

    with (
        # Config reading
        patch("src.weekly_pipeline.get_config", return_value=mock_config),
        patch("src.weekly_pipeline.load_user_config", return_value=mock_user_cfg),
        patch("src.weekly_pipeline.read_config_from_sheet", return_value={}),
        patch("src.weekly_pipeline.get_config_tab_name", return_value="Config"),
        patch("src.weekly_pipeline.get_claude_prompts", return_value={}),
        # Service constructors
        patch("src.weekly_pipeline.SheetsClient") as mock_sheets,
        patch("src.weekly_pipeline.DriveClient"),
        patch("src.weekly_pipeline.ClaudeInvoker") as mock_claude,
        patch("src.weekly_pipeline.EmailSender") as mock_email,
        patch("src.weekly_pipeline.Database") as mock_db,
        # Infrastructure
        patch("src.weekly_pipeline.CacheManager"),
        patch("src.weekly_pipeline.PhaseTracker") as mock_tracker_cls,
        patch("src.weekly_pipeline.SentTracker"),
        patch("src.weekly_pipeline.ConfigRefresher"),
        # Checkpointing
        patch("src.weekly_pipeline.get_resume_phase", return_value=None),
        patch("src.weekly_pipeline.clear_checkpoint"),
        patch("src.weekly_pipeline.start_run"),
        patch("src.weekly_pipeline.mark_phase_complete"),
    ):
        mock_sheets.return_value.read_all.return_value = []
        mock_sheets.return_value.get_headers.return_value = []

        mock_db.return_value.get_listings.return_value = []
        mock_db.return_value.get_listing_by_url.return_value = None
        mock_db.return_value.get_listing_by_id.return_value = None
        mock_db.return_value.insert_listing = Mock()
        # WeeklyPipeline hard-fails if no zip codes are configured; the
        # search-area mock at mock_user_cfg.search_areas = ["Springfield",
        # "Oakdale"] documents intent, but the pipeline reads zips from
        # the DB rather than re-deriving from areas. Stub the lookup.
        mock_db.return_value.get_user_zip_codes.return_value = ["80004", "80001"]
        mock_db.return_value.save_user_config = Mock()
        mock_db.return_value.session = Mock()

        # PhaseTracker must report nothing as complete, or streaming stages skip work
        mock_tracker_cls.return_value.is_complete.return_value = False

        yield {
            "config": mock_config,
            "user_config": mock_user_cfg,
            "sheets": mock_sheets,
            "claude": mock_claude,
            "email": mock_email,
            "db": mock_db,
        }


@pytest.fixture
def mock_streaming_leaf_calls():
    """Mock leaf-level API calls in the streaming pipeline stages.

    The generator composition (scrape -> enrich -> claude) runs for real.
    Only the actual external HTTP/API calls are mocked.
    """
    mock_analysis = _make_mock_analysis()

    with (
        # Scraper phase: Apify API
        patch("src.pipeline.scraper_phase.scrape_zillow_by_zip") as mock_scrape,
        patch("src.pipeline.scraper_phase.reset_session_spend"),
        patch("src.pipeline.scraper_phase.get_session_spend", return_value=0.0),
        # Enrich phase: Google Maps, HowLoud, Distance
        patch("src.pipeline.enrich_phase.GoogleMapsGeocoder") as mock_geocoder,
        patch("src.pipeline.enrich_phase.HowLoudClient") as mock_howloud,
        patch("src.pipeline.enrich_phase.calculate_commutes_to_destinations") as mock_commutes,
        patch("src.pipeline.enrich_phase.get_all_commute_destinations", return_value=[
            {"name": "work", "address": "Springfield, CA", "coords": (39.79, -104.96)},
        ]),
        patch("src.pipeline.enrich_phase.get_config") as mock_enrich_config,
        patch(
            "src.pipeline.enrich_phase.get_all_target_cities",
            return_value=["Springfield", "Oakdale"],
        ),
        # Claude analysis phase: Claude API
        patch(
            "src.pipeline.claude_analysis_phase.analyze_listing_with_claude"
        ) as mock_analyze,
        patch("src.pipeline.claude_analysis_phase.log_scam"),
    ):
        mock_scrape.return_value = [_make_fake_raw_zillow_listing()]

        geocode_result = Mock()
        geocode_result.latitude = 32.8
        geocode_result.longitude = -104.9
        mock_geocoder.return_value.geocode.return_value = geocode_result

        mock_howloud.return_value.get_score_by_coordinates.return_value = {
            "noise_score": 75,
            "noise_level": "moderate",
            "traffic_score": 60,
        }

        mock_commutes.return_value = {
            "work": {"minutes": 15},
            "oakdale": {"minutes": 30},
            "pine_hills": {"minutes": 25},
        }

        mock_enrich_config.return_value.howloud_api_key = "fake-key"

        mock_analyze.return_value = (mock_analysis, {"water": True, "trash": True})

        yield {
            "scrape": mock_scrape,
            "howloud": mock_howloud,
            "commutes": mock_commutes,
            "analyze": mock_analyze,
        }


@pytest.fixture
def mock_remaining_phases():
    """Mock functions called by sequential phases (run after streaming completes)."""
    # Ensure images directory exists (_phase_download_images iterates it)
    Path("images").mkdir(exist_ok=True)

    with (
        patch(
            "src.weekly_pipeline.enrich_demographics",
            return_value={"enriched": 0, "skipped": 0},
        ),
        patch("src.weekly_pipeline.run_utilities_extraction", return_value=0),
        patch(
            "src.weekly_pipeline.download_listing_images",
            return_value={
                "images_downloaded": 0,
                "downloaded": 0,
                "already_exists": 0,
                "errors": [],
            },
        ),
        patch(
            "src.weekly_pipeline.update_db_drive_links", return_value={"updated": 0}
        ),
        patch("src.weekly_pipeline.build_sheet_rows", return_value=[]),
        patch("src.weekly_pipeline.apply_sheet_formatting"),
        patch(
            "src.weekly_pipeline.verify_listing_freshness",
            return_value={"expired_count": 0, "active_count": 0, "skipped_count": 0},
        ),
        patch("src.weekly_pipeline.send_email", return_value={"email_sent": True}),
        # Inline imports in _phase_update_sheet
        patch("src.analysis_store.AnalysisStore"),
        patch("src.sheets.get_columns_for_user", return_value=["URL", "Address"]),
    ):
        yield


@pytest.mark.integration
def test_pipeline_runs_end_to_end(
    mock_pipeline_init, mock_streaming_leaf_calls, mock_remaining_phases
):
    """Pipeline should run through all phases with streaming pipeline composition.

    The streaming generator chain (scrape -> enrich -> claude) executes for real,
    with only leaf-level API calls mocked. Data flows through all three stages.
    """
    from src.weekly_pipeline import WeeklyPipeline

    pipeline = WeeklyPipeline(user_id="dana", test_mode=True)
    pipeline.run()

    # Streaming pipeline processed listings
    assert pipeline.stats["listings_scraped"] > 0
    # test_mode=True auto-skips email
    assert pipeline.stats["email_sent"] is False

    # Verify data flowed through all three streaming stages
    mock_streaming_leaf_calls["scrape"].assert_called()
    mock_streaming_leaf_calls["howloud"].return_value.get_score_by_coordinates.assert_called()
    mock_streaming_leaf_calls["commutes"].assert_called()
    mock_streaming_leaf_calls["analyze"].assert_called()

    # Stats should reflect Claude analysis count
    assert pipeline.stats["claude_analyzed"] > 0


@pytest.mark.integration
def test_pipeline_handles_scraper_failure(mock_pipeline_init):
    """Pipeline should raise DataQualityError when scraping returns no listings.

    Tests the batch-mode data quality gate (streaming mode doesn't have one).
    Uses check_listing_quality which correctly detects empty listing set as critical.
    """
    with patch(
        "src.weekly_pipeline.scrape_all_sources",
        return_value=([], ["Scraper blocked"]),
    ):
        from src.weekly_pipeline import WeeklyPipeline

        pipeline = WeeklyPipeline(user_id="dana", test_mode=True, streaming=False)

        with pytest.raises(DataQualityError):
            pipeline.run()

        # Error was recorded before re-raise
        assert any(
            "data quality" in e.lower() or "critical" in e.lower()
            for e in pipeline.errors
        )
        # Error alert email was sent
        mock_pipeline_init["email"].return_value.send_error_alert.assert_called()


# Multi-user pipeline tests are in test_multiuser_pipeline.py
