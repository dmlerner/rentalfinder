"""Tests for pipeline using sheet mappings."""

from unittest.mock import MagicMock, patch


def test_pipeline_uses_sheet_from_config():
    """Pipeline uses sheet_id from user config."""
    mock_sheets_class = MagicMock()

    with patch("src.weekly_pipeline.Database"):
        with patch("src.weekly_pipeline.SheetsClient", mock_sheets_class):
            with patch("src.weekly_pipeline.DriveClient"):
                with patch("src.weekly_pipeline.EmailSender"):
                    from src.weekly_pipeline import WeeklyPipeline

                    pipeline = WeeklyPipeline(user_id="dana", test_mode=True)

    # SheetsClient should be called with Dana's sheet_id
    mock_sheets_class.assert_called_once()
    call_args = mock_sheets_class.call_args

    # The first positional argument should be Dana's sheet_id
    assert len(call_args.args) >= 1, (
        f"Expected at least 1 arg to SheetsClient, got {len(call_args.args)}: {call_args}"
    )
    assert call_args.args[0] == "YOUR_SHEET_ID", (
        f"Expected Dana's sheet_id, got {call_args.args[0]}"
    )
