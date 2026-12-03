"""Configuration management for rental finder."""

import os
from typing import overload


class Config:
    """Application configuration with sensible defaults."""

    def __init__(self, _config_file: str | None = None):
        """
        Initialize configuration.

        Args:
            _config_file: Path to config file (not implemented yet)
        """
        # API Keys
        self.howloud_api_key = self._get_env_or_file(
            "HOWLOUD_API_KEY", "howloudapikey.txt"
        )

        # Cache settings
        self.cache_enabled = self._get_bool_env("CACHE_ENABLED", True)
        self.cache_ttl_hours = self._get_int_env("CACHE_TTL_HOURS", 24)
        self.cache_max_size_mb = self._get_int_env("CACHE_MAX_SIZE_MB", 100)

        # Geocoding settings
        self.geocoding_enabled = self._get_bool_env("GEOCODING_ENABLED", True)

        # Retry settings
        self.retry_max_attempts = self._get_int_env("RETRY_MAX_ATTEMPTS", 3)
        self.retry_initial_delay = self._get_float_env("RETRY_INITIAL_DELAY", 1.0)
        self.retry_backoff_factor = self._get_float_env("RETRY_BACKOFF_FACTOR", 2.0)

        # Rate limiting
        self.rate_limit_requests_per_second = self._get_float_env("RATE_LIMIT_RPS", 1.0)

        # Scraping settings
        self.scraper_headless = self._get_bool_env("SCRAPER_HEADLESS", True)
        self.scraper_save_debug_html = self._get_bool_env(
            "SCRAPER_SAVE_DEBUG_HTML", False
        )

        # Database
        self.database_path = self._get_env("DATABASE_PATH", "listings.db")

        # Pipeline settings
        self.sheet_id = self._get_env(
            "RENTAL_SHEET_ID", "YOUR_SHEET_ID"
        )
        self.drive_folder_id = self._get_env(
            "RENTAL_DRIVE_FOLDER_ID", "YOUR_DRIVE_FOLDER_ID"
        )
        self.google_credentials_path = self._get_env(
            "GOOGLE_CREDENTIALS_PATH", "google_sheets_credentials.json"
        )
        self.google_maps_key_path = self._get_env(
            "GOOGLE_MAPS_KEY_PATH", "google_maps_api_key.txt"
        )

        # Search settings
        self.target_cities = self._get_list_env(
            "RENTAL_TARGET_CITIES",
            ["Oakdale", "Riverton", "Fairview", "Springfield", "Lakewood"]
        )
        self.max_budget = self._get_int_env("RENTAL_MAX_BUDGET", 2000)
        self.target_budget = self._get_int_env("RENTAL_TARGET_BUDGET", 1500)

        # Demographics scoring weights (sub-weights within demographics score)
        # Formula: white*w + asian*a + hispanic*h + black*b, then scaled to 1-5
        self.demographics_weight_white = self._get_float_env(
            "DEMOGRAPHICS_WEIGHT_WHITE", 1.0
        )
        self.demographics_weight_asian = self._get_float_env(
            "DEMOGRAPHICS_WEIGHT_ASIAN", 0.5
        )
        self.demographics_weight_hispanic = self._get_float_env(
            "DEMOGRAPHICS_WEIGHT_HISPANIC", -0.2
        )
        self.demographics_weight_black = self._get_float_env(
            "DEMOGRAPHICS_WEIGHT_BLACK", -2.0
        )

    @overload
    def _get_env(self, key: str, default: str) -> str: ...

    @overload
    def _get_env(self, key: str, default: None = None) -> str | None: ...

    def _get_env(self, key: str, default: str | None = None) -> str | None:
        """Get value from environment variable."""
        return os.environ.get(key, default)

    def _get_int_env(self, key: str, default: int) -> int:
        """Get integer value from environment variable."""
        value = os.environ.get(key)
        if value is None:
            return default
        try:
            return int(value)
        except ValueError:
            return default

    def _get_float_env(self, key: str, default: float) -> float:
        """Get float value from environment variable."""
        value = os.environ.get(key)
        if value is None:
            return default
        try:
            return float(value)
        except ValueError:
            return default

    def _get_bool_env(self, key: str, default: bool) -> bool:
        """Get boolean value from environment variable."""
        value = os.environ.get(key)
        if value is None:
            return default
        return value.lower() in ("true", "1", "yes", "on")

    def _get_list_env(self, key: str, default: list) -> list:
        """Get list from comma-separated environment variable."""
        value = os.environ.get(key)
        if value is None:
            return default
        return [x.strip() for x in value.split(",") if x.strip()]

    def _get_env_or_file(self, env_key: str, file_path: str) -> str | None:
        """Get value from environment variable or file."""
        # Try environment first
        value = os.environ.get(env_key)
        if value:
            return value

        # Try file
        try:
            with open(file_path) as f:
                return f.read().strip()
        except FileNotFoundError:
            return None


# Global config instance
_config = None


def get_config() -> Config:
    """Get global configuration instance."""
    global _config
    if _config is None:
        _config = Config()
    return _config
