"""Tests for pipeline configuration."""

from config import get_config


def test_config_has_pipeline_settings():
    config = get_config()
    assert hasattr(config, "sheet_id")
    assert hasattr(config, "drive_folder_id")
    assert hasattr(config, "target_cities")
    assert hasattr(config, "max_budget")


def test_config_target_cities_default():
    config = get_config()
    assert "Springfield" in config.target_cities
    assert "Oakdale" in config.target_cities


def test_config_from_env(monkeypatch):
    monkeypatch.setenv("RENTAL_MAX_BUDGET", "3000")
    # Force reload config
    import config as cfg

    cfg._config = None
    new_config = cfg.get_config()
    assert new_config.max_budget == 3000
