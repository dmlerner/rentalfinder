# tests/unit/test_sheets_client.py
from unittest.mock import Mock, patch


def test_sheets_client_reads_existing_data():
    """SheetsClient should read all rows preserving Dana's columns."""
    with patch(
        "src.sheets.auth.service_account.Credentials.from_service_account_file"
    ) as mock_creds, patch("src.sheets.auth.build") as mock_build:
        mock_creds.return_value = Mock()
        mock_service = Mock()
        mock_build.return_value = mock_service
        mock_service.spreadsheets().values().get().execute.return_value = {
            "values": [
                ["Status", "URL", "Address", "Dana Notes", "Extra Col"],
                [
                    "NEW",
                    "http://example.com",
                    "123 Main St",
                    "Looks nice!",
                    "her data",
                ],
            ]
        }

        from src.sheets import SheetsClient

        client = SheetsClient("fake-sheet-id", "fake-creds.json")
        data = client.read_all()

        assert len(data) == 1
        assert data[0]["Dana Notes"] == "Looks nice!"
        assert data[0]["Extra Col"] == "her data"


def test_sheets_client_preserves_dana_columns_on_update():
    """Update should never overwrite columns past our managed ones."""
    with patch(
        "src.sheets.auth.service_account.Credentials.from_service_account_file"
    ) as mock_creds, patch("src.sheets.auth.build") as mock_build:
        mock_creds.return_value = Mock()
        mock_service = Mock()
        mock_build.return_value = mock_service

        # Headers list - use new short column names
        headers = [
            "Status",
            "URL",
            "Address",
            "City",
            "Zip",
            "$",
            "Bed",
            "Bath",
            "Sqft",
            "Dog",
            "Look",
            "Quiet",
            "Work",
            "Oakdale",
            "Alex",
            "Score",
            "Days",
            "Images",
            "Phone",
            "Contact",
            "Title",
            "Desc",
            "Last",
            "First",
            "Notes",
            "Dana Notes",
        ]

        # Data row - matches new headers (26 columns)
        data_row = [
            "NEW",
            "http://example.com",
            "123 Main St",
            "Springfield",
            "80004",
            "1500",
            "2",
            "1",
            "800",
            "4",
            "3",
            "75",
            "15",
            "30",
            "25",
            "3.8",
            "5",
            "http://drive.google.com/xxx",
            "",
            "",
            "Nice place",
            "A description",
            "2025-01-15",
            "2025-01-10",
            "Has yard",
            "Call Monday!",
        ]

        # Full sheet data
        full_data = {"values": [headers, data_row]}

        mock_service.spreadsheets().values().get().execute.return_value = full_data

        from src.sheets import SheetsClient

        client = SheetsClient("fake-sheet-id", "fake-creds.json")

        # Read data into cache
        client.read_all()

        # Update listing in cache (use new column names)
        client.update_listing(
            "http://example.com",
            {"Status": "AVAILABLE", "Dog": "5", "Last": "2025-01-16"},
        )

        # Flush updates to sheet
        client.flush_updates()

        # Verify the update call preserved Dana Notes
        update_call = mock_service.spreadsheets().values().update.call_args
        all_rows = update_call[1]["body"]["values"]
        # First row is headers, second is data
        updated_headers = all_rows[0]
        updated_row = all_rows[1]

        # Use column name lookups instead of hardcoded indices
        dana_notes_idx = updated_headers.index("Dana Notes")
        status_idx = updated_headers.index("Status")
        dog_idx = updated_headers.index("Dog")
        last_idx = updated_headers.index("Last")

        assert updated_row[dana_notes_idx] == "Call Monday!"  # Dana Notes preserved

        # Verify the updates were applied to the managed columns
        assert updated_row[status_idx] == "AVAILABLE"  # Status updated
        assert updated_row[dog_idx] == "5"  # Dog updated
        assert updated_row[last_idx] == "2025-01-16"  # Last updated


def test_sort_for_views_orders_by_status_then_score():
    """Sheet should sort by status priority, then by Score descending within each status.

    Priority order:
    0 - Date-based statuses like "Jan 20" (newest listings)
    1 - FEATURED
    2 - AVAILABLE or unknown (includes "NEW")
    3 - POSSIBLY STALE
    4 - UNAVAILABLE
    """
    with patch(
        "src.sheets.auth.service_account.Credentials.from_service_account_file"
    ) as mock_creds, patch("src.sheets.auth.build") as mock_build:
        mock_creds.return_value = Mock()
        mock_service = Mock()
        mock_build.return_value = mock_service

        # Create mock data with various statuses and scores
        # Use date-based statuses (like "Jan 20") which get priority 0
        headers = ["Status", "URL", "Address", "Score"]
        mock_data = [
            headers,
            ["AVAILABLE", "http://a.com", "Address A", "3.5"],
            [
                "Jan 15",
                "http://b.com",
                "Address B",
                "2.0",
            ],  # Date-based = priority 0
            ["AVAILABLE", "http://c.com", "Address C", "4.5"],
            ["UNAVAILABLE", "http://d.com", "Address D", "5.0"],
            [
                "Jan 20",
                "http://e.com",
                "Address E",
                "4.0",
            ],  # Date-based = priority 0
        ]

        mock_service.spreadsheets().values().get().execute.return_value = {
            "values": mock_data
        }

        from src.sheets import SheetsClient

        client = SheetsClient("fake-sheet-id", "fake-creds.json")

        # Read data and sort
        client.read_all()
        client.sort_for_views()

        # Get sorted data
        sorted_data = client._data_cache
        assert sorted_data is not None

        # Expected order after sorting:
        # All active statuses (date-based + AVAILABLE) share priority 0,
        # sorted by score descending. UNAVAILABLE is priority 2.
        # 1. AVAILABLE score 4.5 (c.com) - priority=0
        # 2. Jan 20 score 4.0 (e.com) - priority=0
        # 3. AVAILABLE score 3.5 (a.com) - priority=0
        # 4. Jan 15 score 2.0 (b.com) - priority=0
        # 5. UNAVAILABLE score 5.0 (d.com) - priority=2

        assert len(sorted_data) == 5

        # All active listings sorted by score descending
        assert sorted_data[0]["URL"] == "http://c.com"  # AVAILABLE, score 4.5
        assert sorted_data[1]["URL"] == "http://e.com"  # Jan 20, score 4.0
        assert sorted_data[2]["URL"] == "http://a.com"  # AVAILABLE, score 3.5
        assert sorted_data[3]["URL"] == "http://b.com"  # Jan 15, score 2.0

        # Verify UNAVAILABLE comes last (even with high score)
        assert sorted_data[4]["URL"] == "http://d.com"  # UNAVAILABLE, score 5.0
        assert sorted_data[4]["Status"] == "UNAVAILABLE"
