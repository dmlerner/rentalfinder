# src/config/refresher.py
"""Periodic config refresh during pipeline runs."""

import logging
import time
from typing import Callable

from src.config_sheet import (
    get_claude_prompts,
    get_config_tab_name,
    merge_config_from_sheet,
    read_config_from_sheet,
    write_config_to_sheet,
)
from src.user_config import UserConfig

logger = logging.getLogger(__name__)


class ConfigRefresher:
    """Periodically refreshes config from sheet during long pipeline runs.

    Usage:
        refresher = ConfigRefresher(
            user_config=user_config,
            sheet_id="...",
            credentials_path="...",
            user_id="dana",
            refresh_interval_seconds=300,  # 5 minutes
        )

        # In pipeline loop:
        if refresher.should_refresh():
            refresher.refresh()
            # Update downstream consumers
            claude_invoker.update_prompts(refresher.claude_prompts)
    """

    def __init__(
        self,
        user_config: UserConfig,
        sheet_id: str,
        credentials_path: str,
        user_id: str,
        refresh_interval_seconds: int = 300,  # 5 minutes
        on_refresh: Callable[[UserConfig], None] | None = None,
    ):
        """Initialize config refresher.

        Args:
            user_config: Initial UserConfig to refresh
            sheet_id: Google Sheet ID containing Config tab
            credentials_path: Path to Google credentials
            user_id: User ID (used for config tab lookup)
            refresh_interval_seconds: How often to check for updates
            on_refresh: Optional callback when config is refreshed
        """
        self.user_config = user_config
        self.sheet_id = sheet_id
        self.credentials_path = credentials_path
        self.user_id = user_id
        self.refresh_interval_seconds = refresh_interval_seconds
        self.on_refresh = on_refresh

        self._last_refresh_time = time.time()
        self._config_tab_name = get_config_tab_name(user_id)
        self._claude_prompts: dict[str, str] = {}

        # Initial load of claude prompts
        self._load_claude_prompts()

    @property
    def claude_prompts(self) -> dict[str, str]:
        """Get current Claude prompts."""
        return self._claude_prompts

    def should_refresh(self) -> bool:
        """Check if enough time has passed to warrant a refresh."""
        return time.time() - self._last_refresh_time >= self.refresh_interval_seconds

    def refresh(self) -> bool:
        """Refresh config from sheet and sync to YAML.

        Returns:
            True if config was successfully refreshed
        """
        try:
            sheet_config = read_config_from_sheet(
                self.sheet_id,
                self.credentials_path,
                sheet_name=self._config_tab_name,
            )

            if sheet_config:
                self.user_config = merge_config_from_sheet(self.user_config, sheet_config)
                self._claude_prompts = get_claude_prompts(sheet_config)
                self._last_refresh_time = time.time()

                # Write config back to sheet (adds any new fields from CONFIG_SCHEMA)
                write_config_to_sheet(
                    spreadsheet_id=self.sheet_id,
                    credentials_path=self.credentials_path,
                    user_config=self.user_config,
                    sheet_name=self._config_tab_name,
                )

                # Save merged config to DB (replaces old YAML sync)
                try:
                    from src.database import ListingDatabase
                    db = ListingDatabase()
                    db.save_user_config(self.user_id, self.user_config)
                except Exception as e:
                    logger.warning(f"Failed to save refreshed config to DB: {e}")

                logger.info(f"Refreshed config from {self._config_tab_name}, updated schema, saved to DB")

                if self.on_refresh:
                    self.on_refresh(self.user_config)

                return True
            else:
                logger.debug(f"No config changes in {self._config_tab_name}")
                self._last_refresh_time = time.time()
                return False

        except Exception as e:
            logger.warning(f"Failed to refresh config: {e}")
            self._last_refresh_time = time.time()  # Don't retry immediately
            return False

    def _load_claude_prompts(self) -> None:
        """Load Claude prompts from sheet config."""
        try:
            sheet_config = read_config_from_sheet(
                self.sheet_id,
                self.credentials_path,
                sheet_name=self._config_tab_name,
            )
            self._claude_prompts = get_claude_prompts(sheet_config)
        except Exception as e:
            logger.debug(f"Could not load Claude prompts: {e}")
            self._claude_prompts = get_claude_prompts({})

    def force_refresh(self) -> bool:
        """Force an immediate refresh regardless of interval."""
        self._last_refresh_time = 0
        return self.refresh()
