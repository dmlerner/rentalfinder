"""Loader for sheet mappings configuration."""

import json
from pathlib import Path
from typing import Any


_MAPPINGS_PATH = Path(__file__).parent.parent / "config" / "sheet_mappings.json"
_cache: dict[str, Any] | None = None


def load_sheet_mappings() -> dict[str, Any]:
    """Load sheet mappings from JSON file.

    Returns:
        Dict mapping user names to their sheet configuration.
        Each entry has at least 'sheet_id' key.

    Raises:
        FileNotFoundError: If mappings file doesn't exist
    """
    global _cache

    if _cache is not None:
        return _cache

    if not _MAPPINGS_PATH.exists():
        raise FileNotFoundError(
            f"Sheet mappings file not found at {_MAPPINGS_PATH}"
        )

    with open(_MAPPINGS_PATH) as f:
        _cache = json.load(f)

    return _cache


def get_sheet_id_for_user(user_id: str) -> str:
    """Get the spreadsheet ID for a specific user.

    Args:
        user_id: User identifier (e.g., "dana", "alex", "kim")

    Returns:
        Google Sheets spreadsheet ID

    Raises:
        KeyError: If user not found in mappings
    """
    mappings = load_sheet_mappings()

    if user_id not in mappings:
        available = list(mappings.keys())
        raise KeyError(
            f"User '{user_id}' not found in sheet mappings. "
            f"Available users: {available}"
        )

    return mappings[user_id]["sheet_id"]


def list_mapped_users() -> list[str]:
    """List all users that have sheet mappings."""
    return list(load_sheet_mappings().keys())
