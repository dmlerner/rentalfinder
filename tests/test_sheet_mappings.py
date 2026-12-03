"""Tests for sheet mappings file."""

import pytest
import json
from pathlib import Path


def test_sheet_mappings_file_exists():
    """Sheet mappings file exists with required users."""
    mappings_path = Path(__file__).parent.parent / "config" / "sheet_mappings.json"
    assert mappings_path.exists(), "config/sheet_mappings.json must exist"

    with open(mappings_path) as f:
        mappings = json.load(f)

    assert "dana" in mappings
    assert "alex" in mappings
    assert "kim" in mappings


def test_sheet_mappings_have_required_fields():
    """Each user mapping has sheet_id field."""
    mappings_path = Path(__file__).parent.parent / "config" / "sheet_mappings.json"

    with open(mappings_path) as f:
        mappings = json.load(f)

    for user_name, user_data in mappings.items():
        assert "sheet_id" in user_data, f"{user_name} missing sheet_id"
        assert user_data["sheet_id"], f"{user_name} has empty sheet_id"
