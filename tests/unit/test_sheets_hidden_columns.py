"""Tests for user-specific column visibility."""

from src.sheets import get_columns_for_user


def test_get_columns_excludes_hidden():
    """Hidden columns are excluded from column list."""
    hidden = ["Dog", "Oakdale", "Alex"]
    columns = get_columns_for_user(hidden_columns=hidden)

    assert "Dog" not in columns
    assert "Oakdale" not in columns
    assert "Alex" not in columns
    # Standard columns still present
    assert "Address" in columns
    assert "$" in columns
    assert "Score" in columns


def test_get_columns_includes_all_by_default():
    """With no hidden columns, all default columns included."""
    columns = get_columns_for_user(hidden_columns=[])

    assert "Dog" in columns
    assert "Oakdale" in columns
    assert "Address" in columns


def test_get_columns_adds_dynamic_commute_destinations():
    """Dynamic commute destination columns are added even if not in DEFAULT_COLUMN_ORDER."""
    destinations = [
        {"name": "work", "weight": 0.5},
        {"name": "wisdom", "weight": 0.5},
    ]
    columns = get_columns_for_user(hidden_columns=["Dog", "Oakdale", "Alex"], commute_destinations=destinations)

    # "Work" is in DEFAULT_COLUMN_ORDER, should still be present
    assert "Work" in columns
    # "Wisdom" is NOT in DEFAULT_COLUMN_ORDER but should be added
    assert "Wisdom" in columns
    # "Wisdom" should appear after "Score" (in the distance group)
    wisdom_idx = columns.index("Wisdom")
    score_idx = columns.index("Score")
    assert wisdom_idx > score_idx


def test_get_columns_does_not_add_hidden_dynamic_columns():
    """Dynamic commute columns that are also in hidden_columns are not added."""
    destinations = [{"name": "work", "weight": 1.0}]
    columns = get_columns_for_user(hidden_columns=["Work"], commute_destinations=destinations)
    assert "Work" not in columns
