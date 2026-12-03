# tests/unit/test_sheet_formatting.py
"""Tests for sheet formatting functions."""

from unittest.mock import Mock

import pytest

from src.sheet_formatting import (
    COLUMN_FORMAT_FIXED,
    GRADIENT_COLUMNS,
    apply_column_formatting,
    apply_conditional_formatting,
    apply_dropdowns,
)


@pytest.fixture
def mock_service():
    """Create a mock Google Sheets service."""
    service = Mock()
    sheet = Mock()
    service.spreadsheets.return_value = sheet

    # Mock get() for fetching existing conditional formats
    sheet.get.return_value.execute.return_value = {
        "sheets": [
            {
                "properties": {"sheetId": 0},
                "conditionalFormats": [],
            }
        ]
    }

    # Mock batchUpdate
    sheet.batchUpdate.return_value.execute.return_value = {}

    return service


class TestApplyConditionalFormatting:
    """Tests for apply_conditional_formatting function."""

    def test_creates_gradient_rules_for_numeric_columns(self, mock_service):
        """Should create gradient formatting rules for numeric columns."""
        headers = ["URL", "Address", "$", "Sqft", "Score", "Status"]
        row_count = 10

        apply_conditional_formatting(mock_service, "sheet123", 0, headers, row_count)

        # Get the batchUpdate call
        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        assert len(calls) >= 1

        # Find the call with addConditionalFormatRule requests
        batch_call = calls[-1]
        body = batch_call[1]["body"]
        requests = body["requests"]

        # Find gradient rules
        gradient_rules = [
            r
            for r in requests
            if "addConditionalFormatRule" in r
            and "gradientRule" in r["addConditionalFormatRule"]["rule"]
        ]

        # Should have rules for $, Sqft, Score (which are in headers and GRADIENT_COLUMNS)
        gradient_cols_in_headers = [
            col for col, _ in GRADIENT_COLUMNS if col in headers
        ]
        assert len(gradient_rules) == len(gradient_cols_in_headers)

    def test_dynamic_commute_columns_get_gradient_formatting(self, mock_service):
        """Dynamic commute columns should get lower-is-better gradient formatting."""
        headers = ["$", "Work", "Wisdom", "Score"]
        row_count = 10

        apply_conditional_formatting(
            mock_service, "sheet123", 0, headers, row_count,
            commute_columns=["Work", "Wisdom"],
        )

        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        batch_call = calls[-1]
        requests = batch_call[1]["body"]["requests"]

        gradient_rules = [
            r
            for r in requests
            if "addConditionalFormatRule" in r
            and "gradientRule" in r["addConditionalFormatRule"]["rule"]
        ]

        # Should have gradient rules for $, Score (static) + Work, Wisdom (dynamic)
        static_in_headers = [col for col, _ in GRADIENT_COLUMNS if col in headers]
        assert len(gradient_rules) == len(static_in_headers) + 2

        # Verify Work and Wisdom columns have lower-is-better (green at min)
        for col_name in ["Work", "Wisdom"]:
            col_idx = headers.index(col_name)
            rule = next(
                r for r in gradient_rules
                if r["addConditionalFormatRule"]["rule"]["ranges"][0]["startColumnIndex"] == col_idx
            )
            gradient = rule["addConditionalFormatRule"]["rule"]["gradientRule"]
            # Lower is better: green at min, red at max
            assert gradient["minpoint"]["color"]["green"] > gradient["minpoint"]["color"]["red"]
            assert gradient["maxpoint"]["color"]["red"] > gradient["maxpoint"]["color"]["green"]

    def test_gradient_colors_swap_based_on_higher_is_better(self, mock_service):
        """Higher-is-better columns should have green at max, lower-is-better should have green at min."""
        headers = ["$", "Score"]  # $ is lower_is_better, Score is higher_is_better
        row_count = 5

        apply_conditional_formatting(mock_service, "sheet123", 0, headers, row_count)

        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        batch_call = calls[-1]
        requests = batch_call[1]["body"]["requests"]

        gradient_rules = [
            r
            for r in requests
            if "addConditionalFormatRule" in r
            and "gradientRule" in r["addConditionalFormatRule"]["rule"]
        ]

        # Should have 2 gradient rules
        assert len(gradient_rules) == 2

        # Find the rules by column index
        rules_by_col = {}
        for rule in gradient_rules:
            col_idx = rule["addConditionalFormatRule"]["rule"]["ranges"][0][
                "startColumnIndex"
            ]
            rules_by_col[col_idx] = rule

        # $ is column 0 (lower is better - green at min)
        price_rule = rules_by_col[0]["addConditionalFormatRule"]["rule"]["gradientRule"]
        assert (
            price_rule["minpoint"]["color"]["green"]
            > price_rule["minpoint"]["color"]["red"]
        )

        # Score is column 1 (higher is better - green at max)
        score_rule = rules_by_col[1]["addConditionalFormatRule"]["rule"]["gradientRule"]
        assert (
            score_rule["maxpoint"]["color"]["green"]
            > score_rule["maxpoint"]["color"]["red"]
        )

    def test_creates_status_column_rules(self, mock_service):
        """Should create boolean rules for Status column values."""
        headers = ["Status", "URL"]
        row_count = 10

        apply_conditional_formatting(mock_service, "sheet123", 0, headers, row_count)

        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        batch_call = calls[-1]
        requests = batch_call[1]["body"]["requests"]

        # Find boolean rules (status rules)
        boolean_rules = [
            r
            for r in requests
            if "addConditionalFormatRule" in r
            and "booleanRule" in r["addConditionalFormatRule"]["rule"]
        ]

        # Should have rules for UNAVAILABLE, POSSIBLY STALE, FEATURED, and date-based
        status_values = []
        for rule in boolean_rules:
            condition = rule["addConditionalFormatRule"]["rule"]["booleanRule"][
                "condition"
            ]
            if condition["type"] in ("TEXT_EQ", "TEXT_CONTAINS"):
                status_values.append(condition["values"][0]["userEnteredValue"])

        assert "UNAVAILABLE" in status_values
        assert "POSSIBLY STALE" in status_values
        assert "FEATURED" in status_values

    def test_clears_existing_rules_before_applying(self, mock_service):
        """Should delete existing conditional format rules before adding new ones."""
        # Mock existing rules
        mock_service.spreadsheets().get.return_value.execute.return_value = {
            "sheets": [
                {
                    "properties": {"sheetId": 0},
                    "conditionalFormats": [
                        {"rule": {}},
                        {"rule": {}},
                    ],
                }
            ]
        }

        headers = ["Status", "Score"]
        row_count = 5

        apply_conditional_formatting(mock_service, "sheet123", 0, headers, row_count)

        # Should have 2 batchUpdate calls: one to delete, one to add
        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        assert len(calls) == 2

        # First call should be deletes
        delete_body = calls[0][1]["body"]
        delete_requests = delete_body["requests"]
        assert all("deleteConditionalFormatRule" in r for r in delete_requests)
        assert len(delete_requests) == 2  # Two existing rules


class TestApplyColumnFormatting:
    """Tests for apply_column_formatting function."""

    def test_sets_clip_wrap_strategy(self, mock_service):
        """Should set CLIP wrap strategy for all columns."""
        headers = ["URL", "Address", "Desc"]
        row_count = 10

        apply_column_formatting(mock_service, "sheet123", 0, headers, row_count)

        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        batch_call = calls[-1]
        requests = batch_call[1]["body"]["requests"]

        # Find repeatCell request with CLIP
        clip_requests = [
            r
            for r in requests
            if "repeatCell" in r
            and r["repeatCell"]
            .get("cell", {})
            .get("userEnteredFormat", {})
            .get("wrapStrategy")
            == "CLIP"
        ]

        assert len(clip_requests) == 1
        clip_req = clip_requests[0]["repeatCell"]
        assert clip_req["range"]["startColumnIndex"] == 0
        assert clip_req["range"]["endColumnIndex"] == len(headers)

    def test_sets_fixed_widths_for_configured_columns(self, mock_service):
        """Should set fixed pixel widths for URL, Images, Desc, Notes columns."""
        headers = ["URL", "Address", "Desc", "Images", "Notes"]
        row_count = 10

        apply_column_formatting(mock_service, "sheet123", 0, headers, row_count)

        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        batch_call = calls[-1]
        requests = batch_call[1]["body"]["requests"]

        # Find updateDimensionProperties for columns
        dimension_updates = [
            r
            for r in requests
            if "updateDimensionProperties" in r
            and r["updateDimensionProperties"]["range"]["dimension"] == "COLUMNS"
        ]

        # Should have updates for URL, Desc, Images, Notes (4 fixed-width columns)
        fixed_cols = [col for col in headers if col in COLUMN_FORMAT_FIXED]
        assert len(dimension_updates) == len(fixed_cols)

        # Verify specific widths
        for update in dimension_updates:
            col_idx = update["updateDimensionProperties"]["range"]["startIndex"]
            col_name = headers[col_idx]
            expected_width = COLUMN_FORMAT_FIXED[col_name]
            actual_width = update["updateDimensionProperties"]["properties"][
                "pixelSize"
            ]
            assert actual_width == expected_width, (
                f"{col_name} should be {expected_width}px"
            )

    def test_auto_resizes_non_fixed_columns(self, mock_service):
        """Should auto-resize columns that don't have fixed widths."""
        headers = ["URL", "Address", "City", "Desc"]
        row_count = 10

        apply_column_formatting(mock_service, "sheet123", 0, headers, row_count)

        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        batch_call = calls[-1]
        requests = batch_call[1]["body"]["requests"]

        # Find autoResizeDimensions requests
        auto_resize = [r for r in requests if "autoResizeDimensions" in r]

        # Address and City should be auto-resized (URL and Desc are fixed)
        non_fixed_cols = [col for col in headers if col not in COLUMN_FORMAT_FIXED]
        assert len(auto_resize) == len(non_fixed_cols)

    def test_resets_row_heights(self, mock_service):
        """Should reset row heights to 21 pixels."""
        headers = ["URL", "Address"]
        row_count = 10

        apply_column_formatting(mock_service, "sheet123", 0, headers, row_count)

        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        batch_call = calls[-1]
        requests = batch_call[1]["body"]["requests"]

        # Find row dimension update
        row_updates = [
            r
            for r in requests
            if "updateDimensionProperties" in r
            and r["updateDimensionProperties"]["range"]["dimension"] == "ROWS"
        ]

        assert len(row_updates) == 1
        assert (
            row_updates[0]["updateDimensionProperties"]["properties"]["pixelSize"] == 21
        )

    def test_does_nothing_with_empty_headers(self, mock_service):
        """Should return early if headers is empty."""
        apply_column_formatting(mock_service, "sheet123", 0, [], 10)

        # No batchUpdate should be called
        mock_service.spreadsheets().batchUpdate.assert_not_called()


class TestApplyDropdowns:
    """Tests for apply_dropdowns function."""

    def test_creates_rating_dropdown(self, mock_service):
        """Should create dropdown validation for Rating column."""
        headers = ["URL", "Address", "Rating"]
        row_count = 10

        apply_dropdowns(mock_service, "sheet123", 0, headers, row_count)

        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        batch_call = calls[-1]
        requests = batch_call[1]["body"]["requests"]

        # Find setDataValidation for Rating
        validations = [r for r in requests if "setDataValidation" in r]

        assert len(validations) >= 1

        # Find Rating validation
        rating_idx = headers.index("Rating")
        rating_validation = None
        for v in validations:
            if v["setDataValidation"]["range"]["startColumnIndex"] == rating_idx:
                rating_validation = v["setDataValidation"]
                break

        assert rating_validation is not None
        condition = rating_validation["rule"]["condition"]
        assert condition["type"] == "ONE_OF_LIST"

        values = [v["userEnteredValue"] for v in condition["values"]]
        assert "1" in values
        assert "2" in values
        assert "3" in values
        assert "4" in values
        assert "5" in values

    def test_creates_state_dropdown(self, mock_service):
        """Should create dropdown validation for State column."""
        headers = ["URL", "State", "Address"]
        row_count = 10

        apply_dropdowns(mock_service, "sheet123", 0, headers, row_count)

        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        batch_call = calls[-1]
        requests = batch_call[1]["body"]["requests"]

        # Find State validation
        state_idx = headers.index("State")
        state_validation = None
        for r in requests:
            if "setDataValidation" in r:
                if r["setDataValidation"]["range"]["startColumnIndex"] == state_idx:
                    state_validation = r["setDataValidation"]
                    break

        assert state_validation is not None
        condition = state_validation["rule"]["condition"]
        assert condition["type"] == "ONE_OF_LIST"

        values = [v["userEnteredValue"] for v in condition["values"]]
        assert "Available" in values
        assert "Contacted" in values
        assert "Toured" in values
        assert "Applied" in values
        assert "Rejected" in values
        assert "Removed" in values

    def test_dropdowns_not_strict(self, mock_service):
        """Dropdowns should allow other values (strict=False)."""
        headers = ["Rating", "State"]
        row_count = 5

        apply_dropdowns(mock_service, "sheet123", 0, headers, row_count)

        calls = mock_service.spreadsheets().batchUpdate.call_args_list
        batch_call = calls[-1]
        requests = batch_call[1]["body"]["requests"]

        for r in requests:
            if "setDataValidation" in r:
                assert r["setDataValidation"]["rule"]["strict"] is False

    def test_does_nothing_without_rating_or_state(self, mock_service):
        """Should not create any validations if neither Rating nor State in headers."""
        headers = ["URL", "Address", "Price"]
        row_count = 10

        apply_dropdowns(mock_service, "sheet123", 0, headers, row_count)

        # No batchUpdate should be called
        mock_service.spreadsheets().batchUpdate.assert_not_called()

    def test_does_nothing_with_empty_headers(self, mock_service):
        """Should return early if headers is empty."""
        apply_dropdowns(mock_service, "sheet123", 0, [], 10)

        # No batchUpdate should be called
        mock_service.spreadsheets().batchUpdate.assert_not_called()


class TestConstants:
    """Tests for module constants."""

    def test_gradient_columns_has_expected_entries(self):
        """GRADIENT_COLUMNS should contain expected column definitions."""
        col_names = [col for col, _ in GRADIENT_COLUMNS]

        # Key expected columns
        assert "$" in col_names
        assert "Score" in col_names
        assert "Sqft" in col_names
        assert "Days" in col_names

    def test_gradient_columns_direction_makes_sense(self):
        """Higher-is-better flag should make semantic sense."""
        cols_dict = {col: higher for col, higher in GRADIENT_COLUMNS}

        # Lower is better
        assert cols_dict["$"] is False  # Lower price is better
        assert cols_dict["Days"] is False  # Fresher (fewer days) is better

        # Higher is better
        assert cols_dict["Score"] is True  # Higher score is better
        assert cols_dict["Sqft"] is True  # More space is better
        assert cols_dict["Dog"] is True  # Higher dog rating is better

    def test_commute_columns_not_hardcoded_in_gradient(self):
        """Commute destination columns should NOT be in static GRADIENT_COLUMNS."""
        col_names = [col for col, _ in GRADIENT_COLUMNS]
        # These are user-specific, handled dynamically via commute_columns param
        assert "Work" not in col_names
        assert "Oakdale" not in col_names
        assert "Alex" not in col_names

    def test_column_format_fixed_has_expected_entries(self):
        """COLUMN_FORMAT_FIXED should contain expected column widths."""
        assert "URL" in COLUMN_FORMAT_FIXED
        assert "Desc" in COLUMN_FORMAT_FIXED
        assert "Notes" in COLUMN_FORMAT_FIXED

        # URL should be narrow
        assert COLUMN_FORMAT_FIXED["URL"] < 100

        # Desc should be wide
        assert COLUMN_FORMAT_FIXED["Desc"] >= 200
