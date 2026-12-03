"""Conditional formatting rule builders for Google Sheets."""

from .colors import COLORS
from .columns import GRADIENT_COLUMNS, UTILITY_COLUMNS


def make_column_range(sheet_id: int, col_idx: int, end_row: int) -> dict:
    """Create a column range dictionary for the Sheets API.

    Args:
        sheet_id: The sheet ID (numeric)
        col_idx: Column index (0-based)
        end_row: End row index

    Returns:
        Range dictionary
    """
    return {
        "sheetId": sheet_id,
        "startRowIndex": 1,
        "endRowIndex": end_row,
        "startColumnIndex": col_idx,
        "endColumnIndex": col_idx + 1,
    }


def make_boolean_rule(
    col_range: dict,
    condition_type: str,
    value: str,
    color: dict,
) -> dict:
    """Create a boolean conditional format rule.

    Args:
        col_range: Range dictionary
        condition_type: Type of condition (TEXT_EQ, TEXT_CONTAINS, etc.)
        value: Value to match
        color: Background color dictionary

    Returns:
        Rule request dictionary
    """
    return {
        "addConditionalFormatRule": {
            "rule": {
                "ranges": [col_range],
                "booleanRule": {
                    "condition": {
                        "type": condition_type,
                        "values": [{"userEnteredValue": value}],
                    },
                    "format": {
                        "backgroundColor": color,
                    },
                },
            },
            "index": 0,
        }
    }


def make_gradient_rule(
    col_range: dict,
    min_color: dict,
    mid_color: dict,
    max_color: dict,
) -> dict:
    """Create a gradient conditional format rule.

    Args:
        col_range: Range dictionary
        min_color: Color for minimum values
        mid_color: Color for median values
        max_color: Color for maximum values

    Returns:
        Rule request dictionary
    """
    return {
        "addConditionalFormatRule": {
            "rule": {
                "ranges": [col_range],
                "gradientRule": {
                    "minpoint": {
                        "color": min_color,
                        "type": "MIN",
                    },
                    "midpoint": {
                        "color": mid_color,
                        "type": "PERCENTILE",
                        "value": "50",
                    },
                    "maxpoint": {
                        "color": max_color,
                        "type": "MAX",
                    },
                },
            },
            "index": 0,
        }
    }


def build_status_rules(headers: list[str], sheet_id: int, end_row: int) -> list[dict]:
    """Build conditional formatting rules for the Status column.

    Args:
        headers: List of column headers
        sheet_id: The sheet ID (numeric)
        end_row: End row index for the range

    Returns:
        List of formatting rule requests
    """
    if "Status" not in headers:
        return []

    status_idx = headers.index("Status")
    status_range = make_column_range(sheet_id, status_idx, end_row)

    # Define status-color mappings
    status_rules = [
        ("UNAVAILABLE", COLORS["red"], "TEXT_EQ"),
        ("POSSIBLY STALE", COLORS["orange"], "TEXT_EQ"),
        ("FEATURED", COLORS["blue"], "TEXT_EQ"),
        (
            " ",
            COLORS["light_green"],
            "TEXT_CONTAINS",
        ),  # Date-based statuses have spaces
    ]

    return [
        make_boolean_rule(status_range, condition_type, value, color)
        for value, color, condition_type in status_rules
    ]


def build_gradient_rules(
    headers: list[str],
    sheet_id: int,
    end_row: int,
    commute_columns: list[str] | None = None,
) -> list[dict]:
    """Build gradient formatting rules for numeric columns.

    Args:
        headers: List of column headers
        sheet_id: The sheet ID (numeric)
        end_row: End row index for the range
        commute_columns: Dynamic commute destination column names (e.g. ["Work", "Wisdom"]).
            These get lower-is-better gradient formatting (green = short commute).

    Returns:
        List of formatting rule requests
    """
    requests = []

    # Static gradient columns
    all_columns: list[tuple[str, bool]] = list(GRADIENT_COLUMNS)

    # Add dynamic commute destination columns (lower commute time = better)
    if commute_columns:
        for col_name in commute_columns:
            all_columns.append((col_name, False))

    for col_name, higher_is_better in all_columns:
        if col_name not in headers:
            continue

        col_idx = headers.index(col_name)
        col_range = make_column_range(sheet_id, col_idx, end_row)

        # Swap min/max colors based on whether higher is better
        if higher_is_better:
            min_color, max_color = COLORS["red"], COLORS["green"]
        else:
            min_color, max_color = COLORS["green"], COLORS["red"]

        requests.append(
            make_gradient_rule(col_range, min_color, COLORS["yellow"], max_color)
        )

    return requests


def build_utility_rules(headers: list[str], sheet_id: int, end_row: int) -> list[dict]:
    """Build formatting rules for utility columns (checkmark/x).

    Args:
        headers: List of column headers
        sheet_id: The sheet ID (numeric)
        end_row: End row index for the range

    Returns:
        List of formatting rule requests
    """
    requests = []

    for col_name in UTILITY_COLUMNS:
        if col_name not in headers:
            continue

        col_idx = headers.index(col_name)
        col_range = make_column_range(sheet_id, col_idx, end_row)

        # checkmark (included) = green
        requests.append(
            make_boolean_rule(col_range, "TEXT_EQ", "\u2713", COLORS["light_green"])
        )
        # x (tenant pays) = red
        requests.append(
            make_boolean_rule(col_range, "TEXT_EQ", "\u2717", COLORS["light_red"])
        )

    return requests


def build_rating_rules(headers: list[str], sheet_id: int, end_row: int) -> list[dict]:
    """Build formatting rules for Rating column (1-5, red to green).

    Args:
        headers: List of column headers
        sheet_id: The sheet ID (numeric)
        end_row: End row index for the range

    Returns:
        List of formatting rule requests
    """
    if "Rating" not in headers:
        return []

    col_idx = headers.index("Rating")
    col_range = make_column_range(sheet_id, col_idx, end_row)

    # 1=red, 2=orange, 3=yellow, 4=lime, 5=green
    rating_colors = [
        ("1", COLORS["red"]),
        ("2", COLORS["orange"]),
        ("3", COLORS["yellow"]),
        ("4", COLORS["lime"]),
        ("5", COLORS["green"]),
    ]

    return [
        make_boolean_rule(col_range, "TEXT_EQ", value, color)
        for value, color in rating_colors
    ]


def build_state_rules(headers: list[str], sheet_id: int, end_row: int) -> list[dict]:
    """Build formatting rules for State column.

    Early states are yellow/neutral, progressing states go greener,
    negative outcomes (Rejected, Removed) are red.

    Args:
        headers: List of column headers
        sheet_id: The sheet ID (numeric)
        end_row: End row index for the range

    Returns:
        List of formatting rule requests
    """
    if "State" not in headers:
        return []

    col_idx = headers.index("State")
    col_range = make_column_range(sheet_id, col_idx, end_row)

    # Progress: Available (early) -> Applied (late/good), Rejected/Removed = bad
    state_colors = [
        ("Available", COLORS["yellow"]),      # early/neutral
        ("Contacted", COLORS["lime"]),        # progressing
        ("Toured", COLORS["light_green"]),    # good progress
        ("Applied", COLORS["green"]),         # great progress
        ("Rejected", COLORS["red"]),          # negative outcome
        ("Removed", COLORS["light_red"]),     # gone/unavailable
    ]

    return [
        make_boolean_rule(col_range, "TEXT_EQ", value, color)
        for value, color in state_colors
    ]
