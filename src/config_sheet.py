# src/config_sheet.py
"""Read/write user configuration from Google Sheets.

Config sheet format:
- Column A: Setting name/description
- Column B: Value

This allows users to edit their config directly in the spreadsheet
instead of editing YAML files.

This module is a thin wrapper around src/config/sheet_reader.py and
src/config/sheet_writer.py for backwards compatibility.
"""

# Re-export everything from the subpackage for backwards compatibility
from src.config.sheet_reader import (
    CONFIG_SCHEMA,
    DEFAULT_CLAUDE_PROMPTS,
    _parse_value,
    get_claude_prompts,
    merge_config_from_sheet,
    read_config_from_sheet,
)
from src.config.sheet_writer import (
    _get_config_value,
    write_config_to_sheet,
)

__all__ = [
    "CONFIG_SCHEMA",
    "DEFAULT_CLAUDE_PROMPTS",
    "read_config_from_sheet",
    "merge_config_from_sheet",
    "get_claude_prompts",
    "write_config_to_sheet",
    "_parse_value",
    "_get_config_value",
    "get_config_tab_name",
]


def get_config_tab_name(user_id: str) -> str:
    """Get the Config tab name for a user.

    Now that each user has their own spreadsheet, the Config tab
    is simply named "Config" (not "Config_username").

    Args:
        user_id: User identifier (ignored, kept for compatibility)

    Returns:
        "Config"
    """
    return "Config"
