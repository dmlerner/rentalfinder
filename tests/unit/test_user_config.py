"""Tests for user configuration loading."""


import pytest

from src.user_config import load_user_config


def test_load_dana_config():
    """Dana's config loads with correct preferences."""
    config = load_user_config("dana")

    assert config.name == "Dana"
    assert config.needs_dog_space == True
    assert config.budget_max == 2000
    assert config.budget_target == 1500
    assert config.work_location is not None
    assert "Springfield" in config.work_location
    assert "Oakdale" in config.search_areas


def test_load_kim_config():
    """Kim's config loads with correct preferences."""
    config = load_user_config("kim")

    assert config.name == "Kim"
    assert config.needs_dog_space == False
    assert config.no_pets_preferred == True
    assert config.budget_max == 2000
    assert "Oakdale" in config.search_areas
    assert "Vista" in config.search_areas


def test_user_not_found():
    """Unknown user raises error."""
    with pytest.raises(FileNotFoundError):
        load_user_config("unknown_user")


def test_sheet_hidden_columns():
    """Users can hide columns from their sheet."""
    dana = load_user_config("dana")
    kim = load_user_config("kim")

    # Dana wants dog columns
    assert "Dog" not in dana.sheet_hidden_columns

    # Kim doesn't care about dogs
    assert "Dog" in kim.sheet_hidden_columns
