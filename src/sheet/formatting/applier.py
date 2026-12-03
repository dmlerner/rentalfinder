"""Apply formatting to Google Sheets."""

import logging

from .columns import COLUMN_FORMAT_FIXED, COLUMN_GROUPS, DROPDOWN_CONFIGS
from .rules import (
    build_gradient_rules,
    build_rating_rules,
    build_state_rules,
    build_status_rules,
    build_utility_rules,
)

logger = logging.getLogger(__name__)


def apply_conditional_formatting(
    service,
    spreadsheet_id,
    sheet_id,
    headers,
    row_count,
    commute_columns: list[str] | None = None,
):
    """Apply conditional formatting to columns.

    - Numeric columns: Green = best, Yellow = median, Red = worst
    - Status column: Color-coded by status type

    Args:
        service: Google Sheets API service object
        spreadsheet_id: The spreadsheet ID
        sheet_id: The sheet ID (numeric)
        headers: List of column headers
        row_count: Number of data rows (excluding header)
        commute_columns: Dynamic commute destination column names for gradient formatting
    """
    sheet = service.spreadsheets()

    # Clear existing rules first
    _clear_existing_rules(sheet, spreadsheet_id, sheet_id)

    end_row = row_count + 1 + 500  # +1 for header, extra room for new rows

    # Build all formatting rules
    requests = []
    requests.extend(build_status_rules(headers, sheet_id, end_row))
    requests.extend(
        build_gradient_rules(headers, sheet_id, end_row, commute_columns=commute_columns)
    )
    requests.extend(build_utility_rules(headers, sheet_id, end_row))
    requests.extend(build_rating_rules(headers, sheet_id, end_row))
    requests.extend(build_state_rules(headers, sheet_id, end_row))

    # Execute batch update
    if requests:
        sheet.batchUpdate(
            spreadsheetId=spreadsheet_id, body={"requests": requests}
        ).execute()
        logger.info(f"Applied conditional formatting to {len(requests)} columns/rules")


def _clear_existing_rules(sheet, spreadsheet_id: str, sheet_id: int) -> None:
    """Clear all existing conditional formatting rules from a sheet.

    Args:
        sheet: Google Sheets API spreadsheets resource
        spreadsheet_id: The spreadsheet ID
        sheet_id: The sheet ID (numeric)
    """
    spreadsheet = sheet.get(
        spreadsheetId=spreadsheet_id,
        fields="sheets.conditionalFormats,sheets.properties.sheetId",
    ).execute()

    # Find the right sheet
    sheet_data = None
    for s in spreadsheet.get("sheets", []):
        if s.get("properties", {}).get("sheetId") == sheet_id:
            sheet_data = s
            break

    existing_rules = sheet_data.get("conditionalFormats", []) if sheet_data else []

    if existing_rules:
        # Delete all existing rules (delete from end to start to avoid index shifting)
        delete_requests = [
            {"deleteConditionalFormatRule": {"sheetId": sheet_id, "index": i}}
            for i in range(len(existing_rules) - 1, -1, -1)
        ]
        sheet.batchUpdate(
            spreadsheetId=spreadsheet_id, body={"requests": delete_requests}
        ).execute()
        logger.info(f"Cleared {len(existing_rules)} existing conditional format rules")


def apply_column_formatting(service, spreadsheet_id, sheet_id, headers, row_count):
    """Apply column widths and text clipping.

    - Auto-fits most columns based on content
    - Sets fixed widths for URL/Images (narrow, just clickable)
    - Sets fixed widths for Desc/Notes (wide)
    - ALL columns use CLIP to keep rows short

    Args:
        service: Google Sheets API service object
        spreadsheet_id: The spreadsheet ID
        sheet_id: The sheet ID (numeric)
        headers: List of column headers
        row_count: Number of data rows (excluding header)
    """
    if not headers:
        return

    sheet = service.spreadsheets()
    total_rows = row_count + 10  # Buffer for new rows

    requests = []

    # Set ALL columns to CLIP (prevents tall rows)
    requests.append(_make_clip_request(sheet_id, len(headers)))

    # Reset all row heights to default (21 pixels)
    requests.append(_make_row_height_request(sheet_id, total_rows))

    # Set fixed width columns and track which ones
    fixed_width_cols = set()
    for col_name, width in COLUMN_FORMAT_FIXED.items():
        if col_name not in headers:
            continue
        col_idx = headers.index(col_name)
        fixed_width_cols.add(col_idx)
        requests.append(_make_column_width_request(sheet_id, col_idx, width))

    # Auto-fit all other columns
    for col_idx in range(len(headers)):
        if col_idx not in fixed_width_cols:
            requests.append(_make_autosize_request(sheet_id, col_idx))

    # Add group borders
    requests.extend(_build_group_border_requests(sheet_id, headers, total_rows))

    if requests:
        sheet.batchUpdate(
            spreadsheetId=spreadsheet_id, body={"requests": requests}
        ).execute()
        logger.info(
            f"Applied column formatting: {len(fixed_width_cols)} fixed, "
            f"{len(headers) - len(fixed_width_cols)} auto-fit, all CLIP"
        )


def _make_clip_request(sheet_id: int, num_columns: int) -> dict:
    """Create a request to set all columns to CLIP wrap strategy.

    Args:
        sheet_id: The sheet ID (numeric)
        num_columns: Number of columns

    Returns:
        Request dictionary
    """
    return {
        "repeatCell": {
            "range": {
                "sheetId": sheet_id,
                "startColumnIndex": 0,
                "endColumnIndex": num_columns,
            },
            "cell": {
                "userEnteredFormat": {
                    "wrapStrategy": "CLIP",
                }
            },
            "fields": "userEnteredFormat.wrapStrategy",
        }
    }


def _make_row_height_request(sheet_id: int, total_rows: int, height: int = 21) -> dict:
    """Create a request to set row heights.

    Args:
        sheet_id: The sheet ID (numeric)
        total_rows: Number of rows
        height: Row height in pixels

    Returns:
        Request dictionary
    """
    return {
        "updateDimensionProperties": {
            "range": {
                "sheetId": sheet_id,
                "dimension": "ROWS",
                "startIndex": 0,
                "endIndex": total_rows,
            },
            "properties": {"pixelSize": height},
            "fields": "pixelSize",
        }
    }


def _make_column_width_request(sheet_id: int, col_idx: int, width: int) -> dict:
    """Create a request to set a column width.

    Args:
        sheet_id: The sheet ID (numeric)
        col_idx: Column index (0-based)
        width: Width in pixels

    Returns:
        Request dictionary
    """
    return {
        "updateDimensionProperties": {
            "range": {
                "sheetId": sheet_id,
                "dimension": "COLUMNS",
                "startIndex": col_idx,
                "endIndex": col_idx + 1,
            },
            "properties": {"pixelSize": width},
            "fields": "pixelSize",
        }
    }


def _make_autosize_request(sheet_id: int, col_idx: int) -> dict:
    """Create a request to auto-size a column.

    Args:
        sheet_id: The sheet ID (numeric)
        col_idx: Column index (0-based)

    Returns:
        Request dictionary
    """
    return {
        "autoResizeDimensions": {
            "dimensions": {
                "sheetId": sheet_id,
                "dimension": "COLUMNS",
                "startIndex": col_idx,
                "endIndex": col_idx + 1,
            }
        }
    }


def apply_dropdowns(service, spreadsheet_id, sheet_id, headers, row_count):
    """Apply dropdown validation for Rating and State columns.

    Args:
        service: Google Sheets API service object
        spreadsheet_id: The spreadsheet ID
        sheet_id: The sheet ID (numeric)
        headers: List of column headers
        row_count: Number of data rows (excluding header)
    """
    if not headers:
        return

    sheet = service.spreadsheets()
    total_rows = row_count + 500  # Buffer for new rows

    requests = []
    for col_name, options in DROPDOWN_CONFIGS:
        if col_name in headers:
            col_idx = headers.index(col_name)
            requests.append(
                _make_dropdown_request(sheet_id, col_idx, total_rows, options)
            )

    if requests:
        sheet.batchUpdate(
            spreadsheetId=spreadsheet_id, body={"requests": requests}
        ).execute()
        logger.info(f"Applied dropdown validation to {len(requests)} columns")


def _make_dropdown_request(
    sheet_id: int,
    col_idx: int,
    total_rows: int,
    options: list[str],
) -> dict:
    """Create a dropdown validation request.

    Args:
        sheet_id: The sheet ID (numeric)
        col_idx: Column index (0-based)
        total_rows: Total rows to apply to
        options: List of dropdown options

    Returns:
        Request dictionary
    """
    return {
        "setDataValidation": {
            "range": {
                "sheetId": sheet_id,
                "startRowIndex": 1,
                "endRowIndex": total_rows,
                "startColumnIndex": col_idx,
                "endColumnIndex": col_idx + 1,
            },
            "rule": {
                "condition": {
                    "type": "ONE_OF_LIST",
                    "values": [{"userEnteredValue": opt} for opt in options],
                },
                "showCustomUi": True,
                "strict": False,  # Allow other values
            },
        }
    }


def _build_group_border_requests(
    sheet_id: int, headers: list[str], total_rows: int
) -> list[dict]:
    """Build requests to draw right borders between column groups.

    Uses COLUMN_GROUPS to find the last column of each group in the actual headers,
    then draws a solid right border on that column.
    """
    header_set = set(headers)
    border_cols: set[int] = set()

    for group in COLUMN_GROUPS:
        # Find the rightmost column of this group that exists in headers
        last_idx = -1
        for col_name in group:
            if col_name in header_set:
                idx = headers.index(col_name)
                if idx > last_idx:
                    last_idx = idx
        if last_idx >= 0:
            border_cols.add(last_idx)

    # Also add border after "Score" (end of scores group, before distance)
    if "Score" in header_set:
        border_cols.add(headers.index("Score"))

    # Find end of distance columns (last commute col before demographics)
    # Distance cols are between Score and the first demographics col
    if "Score" in header_set:
        score_idx = headers.index("Score")
        demo_cols = {"White%", "Black%", "Asian%", "Hisp%"}
        first_demo = len(headers)
        for dc in demo_cols:
            if dc in header_set:
                first_demo = min(first_demo, headers.index(dc))
        # Last column before demographics is end of distance group
        if first_demo > score_idx + 1:
            border_cols.add(first_demo - 1)

    requests = []
    border_style = {
        "style": "SOLID",
        "width": 2,
        "color": {"red": 0.6, "green": 0.6, "blue": 0.6, "alpha": 1},
    }

    for col_idx in sorted(border_cols):
        requests.append({
            "updateBorders": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 0,
                    "endRowIndex": total_rows,
                    "startColumnIndex": col_idx,
                    "endColumnIndex": col_idx + 1,
                },
                "right": border_style,
            }
        })

    if border_cols:
        logger.info(f"Added group borders at {len(border_cols)} column boundaries")

    return requests
