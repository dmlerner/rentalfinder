"""Tests for sheet mappings loader."""

import pytest
from src.sheet_mappings import load_sheet_mappings, get_sheet_id_for_user


def test_load_sheet_mappings():
    """Can load all sheet mappings."""
    mappings = load_sheet_mappings()

    assert isinstance(mappings, dict)
    assert len(mappings) >= 3  # dana, alex, kim
    assert "dana" in mappings


def test_get_sheet_id_for_user():
    """Can get sheet ID for a specific user."""
    sheet_id = get_sheet_id_for_user("dana")

    assert sheet_id is not None
    assert len(sheet_id) > 10  # Google sheet IDs are long


def test_get_sheet_id_for_unknown_user():
    """Unknown user raises KeyError."""
    with pytest.raises(KeyError):
        get_sheet_id_for_user("unknown_user_xyz")
