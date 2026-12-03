# tests/integration/test_sheet_formatting.py
"""Integration test for sheet formatting with sheets client."""

from unittest.mock import MagicMock, patch


def test_sheets_client_formatting_delegates_correctly():
    """SheetsClient formatting methods delegate to sheet_formatting module."""
    from src.sheets import SheetsClient

    # Patch at the actual location where the functions are imported and called
    with (
        patch("src.sheets.client._apply_conditional_formatting") as mock_cond,
        patch("src.sheets.client._apply_column_formatting") as mock_col,
        patch("src.sheets.client._apply_dropdowns") as mock_drop,
    ):
        # Create client with mocked service
        with patch.object(SheetsClient, "__init__", lambda self, *args, **kwargs: None):
            client = SheetsClient.__new__(SheetsClient)
            client.spreadsheet_id = "test_id"
            client.sheet_name = "Test"
            client.service = MagicMock()
            client.sheet = MagicMock()
            client._headers_cache = ["Score", "Status"]
            client._data_cache = [{"Score": "5", "Status": "AVAILABLE"}]

            # Mock helper methods
            client._get_sheet_id = MagicMock(return_value=0)
            client._get_sheet_data = MagicMock(return_value={"conditionalFormats": []})
            client.get_headers = MagicMock(return_value=["Score", "Status"])
            client.read_all = MagicMock(return_value=[{}])

            # Call formatting methods
            client.apply_conditional_formatting()
            client.apply_column_formatting()
            client.apply_dropdowns()

            # Verify delegation
            mock_cond.assert_called_once()
            mock_col.assert_called_once()
            mock_drop.assert_called_once()
