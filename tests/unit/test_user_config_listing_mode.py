"""Test listing_mode support in UserConfig."""
from src.user_config import load_user_config


def test_alex_config_has_listing_mode_buy():
    config = load_user_config("alex")
    assert config.listing_mode == "buy"


def test_dana_config_defaults_to_rent():
    config = load_user_config("dana")
    assert config.listing_mode == "rent"
