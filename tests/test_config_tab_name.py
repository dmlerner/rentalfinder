"""Tests for Config tab naming."""

import pytest
from src.config_sheet import get_config_tab_name


def test_config_tab_name_is_just_config():
    """Config tab is now just 'Config', not 'Config_username'."""
    tab_name = get_config_tab_name("dana")
    assert tab_name == "Config"

    tab_name = get_config_tab_name("kim")
    assert tab_name == "Config"
