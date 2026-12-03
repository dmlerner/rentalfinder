"""Tests for sheet tab initialization."""

import pytest
from unittest.mock import MagicMock, patch
from src.sheet_initializer import REQUIRED_TABS, ensure_sheet_tabs_exist


def test_required_tabs_defined():
    """Required tabs are defined."""
    assert "Listings" in REQUIRED_TABS
    assert "Config" in REQUIRED_TABS
    assert "Golden" in REQUIRED_TABS


def test_ensure_tabs_creates_missing():
    """Creates tabs that don't exist."""
    mock_service = MagicMock()

    # Simulate sheet with only "Listings" tab
    mock_service.spreadsheets().get().execute.return_value = {
        "sheets": [
            {"properties": {"title": "Listings"}}
        ]
    }

    with patch('src.sheet_initializer.create_sheets_service', return_value=(mock_service, mock_service.spreadsheets())):
        created = ensure_sheet_tabs_exist("fake_sheet_id", "/fake/creds")

    # Should have called batchUpdate to create Config and Golden
    assert mock_service.spreadsheets().batchUpdate.called
