"""Tests for passing sheet_name from user config to SheetsClient."""

from unittest.mock import MagicMock, patch


def test_pipeline_passes_sheet_name_to_sheets_client_for_kim():
    """Pipeline passes sheet_name='Listings' for Kim (now using separate spreadsheet)."""
    mock_sheets_class = MagicMock()

    with patch("src.weekly_pipeline.Database"):
        with patch("src.weekly_pipeline.SheetsClient", mock_sheets_class):
            with patch("src.weekly_pipeline.DriveClient"):
                with patch("src.weekly_pipeline.EmailSender"):
                    from src.weekly_pipeline import WeeklyPipeline

                    pipeline = WeeklyPipeline(user_id="kim", test_mode=True)

    # Verify SheetsClient was called with sheet_name="Listings"
    # (all users now use Listings tab in their own separate spreadsheet)
    mock_sheets_class.assert_called_once()
    call_args = mock_sheets_class.call_args

    # The third positional argument should be sheet_name="Listings"
    assert len(call_args.args) >= 3, (
        f"Expected 3 args to SheetsClient, got {len(call_args.args)}: {call_args}"
    )
    assert call_args.args[2] == "Listings", (
        f"Expected sheet_name='Listings', got {call_args.args[2]}"
    )


def test_pipeline_passes_listings_sheet_name_for_dana():
    """Pipeline passes sheet_name='Listings' for Dana."""
    mock_sheets_class = MagicMock()

    with patch("src.weekly_pipeline.Database"):
        with patch("src.weekly_pipeline.SheetsClient", mock_sheets_class):
            with patch("src.weekly_pipeline.DriveClient"):
                with patch("src.weekly_pipeline.EmailSender"):
                    from src.weekly_pipeline import WeeklyPipeline

                    pipeline = WeeklyPipeline(user_id="dana", test_mode=True)

    # Verify SheetsClient was called with sheet_name='Listings'
    mock_sheets_class.assert_called_once()
    call_args = mock_sheets_class.call_args

    # The third positional argument should be 'Listings'
    assert len(call_args.args) >= 3, (
        f"Expected 3 args to SheetsClient, got {len(call_args.args)}: {call_args}"
    )
    assert call_args.args[2] == "Listings", (
        f"Expected sheet_name='Listings', got {call_args.args[2]}"
    )
