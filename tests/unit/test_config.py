"""Unit tests for configuration management."""

from config import Config, get_config


class TestConfig:
    """Test configuration management."""

    def test_default_values(self, monkeypatch):
        """Test default configuration values."""
        # Clear any environment variables
        monkeypatch.delenv("HOWLOUD_API_KEY", raising=False)
        monkeypatch.delenv("CACHE_ENABLED", raising=False)

        config = Config()

        assert config.cache_enabled is True
        assert config.cache_ttl_hours == 24
        assert config.cache_max_size_mb == 100
        assert config.geocoding_enabled is True
        assert config.retry_max_attempts == 3
        assert config.retry_initial_delay == 1.0
        assert config.retry_backoff_factor == 2.0
        assert config.rate_limit_requests_per_second == 1.0
        assert config.scraper_headless is True
        assert config.scraper_save_debug_html is False
        assert config.database_path == "listings.db"

    def test_env_var_overrides(self, monkeypatch):
        """Test environment variable overrides."""
        monkeypatch.setenv("CACHE_ENABLED", "false")
        monkeypatch.setenv("CACHE_TTL_HOURS", "48")
        monkeypatch.setenv("CACHE_MAX_SIZE_MB", "200")
        monkeypatch.setenv("RETRY_MAX_ATTEMPTS", "5")
        monkeypatch.setenv("RETRY_INITIAL_DELAY", "2.5")
        monkeypatch.setenv("DATABASE_PATH", "test.db")

        config = Config()

        assert config.cache_enabled is False
        assert config.cache_ttl_hours == 48
        assert config.cache_max_size_mb == 200
        assert config.retry_max_attempts == 5
        assert config.retry_initial_delay == 2.5
        assert config.database_path == "test.db"

    def test_bool_parsing(self, monkeypatch):
        """Test boolean environment variable parsing."""
        test_cases = [
            ("true", True),
            ("True", True),
            ("1", True),
            ("yes", True),
            ("on", True),
            ("false", False),
            ("False", False),
            ("0", False),
            ("no", False),
            ("off", False),
        ]

        for value, expected in test_cases:
            monkeypatch.setenv("CACHE_ENABLED", value)
            config = Config()
            assert config.cache_enabled == expected, f"Failed for value '{value}'"

    def test_int_parsing_invalid(self, monkeypatch):
        """Test integer parsing with invalid values falls back to default."""
        monkeypatch.setenv("CACHE_TTL_HOURS", "invalid")
        config = Config()
        assert config.cache_ttl_hours == 24  # Should use default

    def test_float_parsing_invalid(self, monkeypatch):
        """Test float parsing with invalid values falls back to default."""
        monkeypatch.setenv("RETRY_INITIAL_DELAY", "not_a_number")
        config = Config()
        assert config.retry_initial_delay == 1.0  # Should use default

    def test_api_key_from_env(self, monkeypatch):
        """Test API key from environment variable."""
        monkeypatch.setenv("HOWLOUD_API_KEY", "test-key-from-env")
        config = Config()
        assert config.howloud_api_key == "test-key-from-env"

    def test_api_key_from_file(self, tmp_path, monkeypatch):
        """Test API key from file."""
        # Change to temp directory
        monkeypatch.chdir(tmp_path)

        # Create API key file
        key_file = tmp_path / "howloudapikey.txt"
        key_file.write_text("test-key-from-file")

        # Ensure no env var
        monkeypatch.delenv("HOWLOUD_API_KEY", raising=False)

        config = Config()
        assert config.howloud_api_key == "test-key-from-file"

    def test_api_key_env_takes_precedence(self, tmp_path, monkeypatch):
        """Test that environment variable takes precedence over file."""
        # Change to temp directory
        monkeypatch.chdir(tmp_path)

        # Create API key file
        key_file = tmp_path / "howloudapikey.txt"
        key_file.write_text("key-from-file")

        # Set env var
        monkeypatch.setenv("HOWLOUD_API_KEY", "key-from-env")

        config = Config()
        assert config.howloud_api_key == "key-from-env"

    def test_get_config_singleton(self):
        """Test that get_config returns singleton instance."""
        config1 = get_config()
        config2 = get_config()
        assert config1 is config2
