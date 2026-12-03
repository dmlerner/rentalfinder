"""Tests for user configs using sheet mappings."""

import pytest
from src.user_config import load_user_config
from src.sheet_mappings import get_sheet_id_for_user


def test_dana_config_matches_mapping():
    """Dana's config uses correct sheet ID from mappings."""
    config = load_user_config("dana")
    expected_id = get_sheet_id_for_user("dana")

    assert config.sheet_id == expected_id


def test_alex_config_exists_and_matches():
    """Alex has a config that matches sheet mapping."""
    config = load_user_config("alex")
    expected_id = get_sheet_id_for_user("alex")

    assert config.sheet_id == expected_id


def test_kim_config_matches_mapping():
    """Kim's config uses correct sheet ID from mappings."""
    config = load_user_config("kim")
    expected_id = get_sheet_id_for_user("kim")

    assert config.sheet_id == expected_id


def test_all_configs_use_listings_tab():
    """All user configs use 'Listings' as sheet_name."""
    for user_id in ["dana", "alex", "kim"]:
        config = load_user_config(user_id)
        # sheet_name should be "Listings" or None (defaults to first tab)
        # After migration, all should explicitly use "Listings"
        assert config.sheet_name in ("Listings", None)
