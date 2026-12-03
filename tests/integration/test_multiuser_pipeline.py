# tests/integration/test_multiuser_pipeline.py
"""Integration tests for multi-user pipeline functionality.

These tests verify that the pipeline correctly loads user-specific configurations
and passes the right parameters to its components.
"""

from unittest.mock import MagicMock, Mock, patch

import pytest

# Store reference to original open for selective mocking
_original_open = open


def _mock_open_api_key(path, *args, **kwargs):
    """Mock open that only intercepts API key file reads."""
    if "google_maps_api_key" in str(path):
        m = MagicMock()
        m.__enter__ = MagicMock(
            return_value=MagicMock(read=MagicMock(return_value="fake-api-key"))
        )
        m.__exit__ = MagicMock(return_value=False)
        return m
    return _original_open(path, *args, **kwargs)


@pytest.fixture
def mock_pipeline_deps():
    """Mock pipeline dependencies to test initialization without external services."""
    mocks = {}

    # Create mock classes
    mock_sheets = MagicMock()
    mock_drive = MagicMock()
    mock_claude = MagicMock()
    mock_email = MagicMock()
    mock_db = MagicMock()

    # Configure mock database
    mock_db.return_value.get_listings.return_value = []
    mock_db.return_value.insert_listing = Mock()

    patches = [
        patch("src.weekly_pipeline.SheetsClient", mock_sheets),
        patch("src.weekly_pipeline.DriveClient", mock_drive),
        patch("src.weekly_pipeline.ClaudeInvoker", mock_claude),
        patch("src.weekly_pipeline.EmailSender", mock_email),
        patch("src.weekly_pipeline.Database", mock_db),
        patch("builtins.open", _mock_open_api_key),
    ]

    for p in patches:
        p.start()

    mocks["sheets"] = mock_sheets
    mocks["drive"] = mock_drive
    mocks["claude"] = mock_claude
    mocks["email"] = mock_email
    mocks["db"] = mock_db
    mocks["_patches"] = patches

    yield mocks

    for p in patches:
        p.stop()


@pytest.mark.integration
def test_dana_pipeline_initializes_with_correct_config(mock_pipeline_deps):
    """Dana's pipeline loads her configuration correctly."""
    from src.weekly_pipeline import WeeklyPipeline

    pipeline = WeeklyPipeline(user_id="dana", test_mode=True)

    # Verify Dana's configuration
    assert pipeline.user_id == "dana"
    assert pipeline.user_config.name == "Dana"
    assert pipeline.user_config.sheet_name == "Listings"  # Dana uses Listings tab
    assert pipeline.user_config.needs_dog_space is True

    # Verify target cities are Dana's search areas
    assert "Oakdale" in pipeline.target_cities
    assert "Riverton" in pipeline.target_cities
    assert "Springfield" in pipeline.target_cities


@pytest.mark.integration
def test_dana_sheets_client_uses_listings_sheet_name(mock_pipeline_deps):
    """Dana's SheetsClient is initialized with sheet_name='Listings'."""
    from src.weekly_pipeline import WeeklyPipeline

    WeeklyPipeline(user_id="dana", test_mode=True)

    # Verify SheetsClient was called with sheet_name='Listings'
    mock_pipeline_deps["sheets"].assert_called_once()
    call_args = mock_pipeline_deps["sheets"].call_args
    # Third positional argument is sheet_name
    assert call_args[0][2] == "Listings"


@pytest.mark.integration
def test_kim_pipeline_initializes_with_correct_config(mock_pipeline_deps):
    """Kim's pipeline loads his configuration correctly."""
    from src.weekly_pipeline import WeeklyPipeline

    pipeline = WeeklyPipeline(user_id="kim", test_mode=True)

    # Verify Kim's configuration
    assert pipeline.user_id == "kim"
    assert pipeline.user_config.name == "Kim"
    assert pipeline.user_config.sheet_name == "Listings"  # All users now use Listings tab in their own spreadsheet
    assert pipeline.user_config.needs_dog_space is False
    assert pipeline.user_config.ev_charging_bonus is True
    assert pipeline.user_config.ac_required is True

    # Verify target cities are Kim's search areas (different from Dana)
    assert "Oakdale" in pipeline.target_cities
    assert "Vista" in pipeline.target_cities
    assert "Springfield" not in pipeline.target_cities  # Not in Kim's areas


@pytest.mark.integration
def test_kim_sheets_client_uses_listings_sheet(mock_pipeline_deps):
    """Kim's SheetsClient is initialized with sheet_name='Listings'."""
    from src.weekly_pipeline import WeeklyPipeline

    WeeklyPipeline(user_id="kim", test_mode=True)

    # Verify SheetsClient was called with sheet_name="Listings" (all users now use Listings in their own spreadsheet)
    mock_pipeline_deps["sheets"].assert_called_once()
    call_args = mock_pipeline_deps["sheets"].call_args
    # Third positional argument is sheet_name
    assert call_args[0][2] == "Listings"


@pytest.mark.integration
def test_invalid_user_raises_file_not_found():
    """Attempting to create pipeline with invalid user raises FileNotFoundError."""
    from src.weekly_pipeline import WeeklyPipeline

    with pytest.raises(FileNotFoundError) as excinfo:
        WeeklyPipeline(user_id="nonexistent_user", test_mode=True)

    assert "nonexistent_user" in str(excinfo.value)


@pytest.mark.integration
def test_dana_scrape_phase_uses_correct_cities(mock_pipeline_deps):
    """Dana's scrape phase passes her search areas to the scraper."""
    with patch("src.weekly_pipeline.scrape_all_sources") as mock_scrape:
        # Mock scrape to return valid data
        mock_scrape.return_value = (
            [
                {
                    "listing_id": "test_1",
                    "url": "http://example.com/listing1",
                    "address": "123 Test St",
                    "city": "Springfield",
                    "price": 1800,
                    "bedrooms": 2,
                    "bathrooms": 1,
                    "sqft": 900,
                    "description": "Beautiful 2BR apartment with fenced yard.",
                    "image_urls": "http://example.com/img1.jpg",
                }
            ],
            [],
        )

        from src.weekly_pipeline import WeeklyPipeline

        pipeline = WeeklyPipeline(user_id="dana", test_mode=True)
        pipeline._phase_scrape()

        # Verify scrape_all_sources was called with Dana's cities
        mock_scrape.assert_called_once()
        call_kwargs = mock_scrape.call_args[1]
        target_cities = call_kwargs["target_cities"]

        assert "Oakdale" in target_cities
        assert "Riverton" in target_cities
        assert "Springfield" in target_cities
        assert pipeline.stats["listings_scraped"] == 1


@pytest.mark.integration
def test_kim_scrape_phase_uses_correct_cities(mock_pipeline_deps):
    """Kim's scrape phase passes his search areas to the scraper."""
    with patch("src.weekly_pipeline.scrape_all_sources") as mock_scrape:
        # Mock scrape to return valid data for Vista
        mock_scrape.return_value = (
            [
                {
                    "listing_id": "test_kim_1",
                    "url": "http://example.com/listing_kim",
                    "address": "456 Vista Way",
                    "city": "Vista",
                    "price": 2000,
                    "bedrooms": 1,
                    "bathrooms": 1,
                    "sqft": 600,
                    "description": "Quiet 1BR apartment with EV charging.",
                    "image_urls": "http://example.com/img2.jpg",
                }
            ],
            [],
        )

        from src.weekly_pipeline import WeeklyPipeline

        pipeline = WeeklyPipeline(user_id="kim", test_mode=True)
        pipeline._phase_scrape()

        # Verify scrape_all_sources was called with Kim's cities
        mock_scrape.assert_called_once()
        call_kwargs = mock_scrape.call_args[1]
        target_cities = call_kwargs["target_cities"]

        assert "Oakdale" in target_cities
        assert "Vista" in target_cities
        assert "Springfield" not in target_cities  # Not in Kim's search areas
        assert pipeline.stats["listings_scraped"] == 1
