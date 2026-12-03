# src/config/yaml_sync.py
"""Sync config from sheet to YAML file.

This makes the Google Sheet the source of truth for configuration.
YAML files are updated from sheet values to keep them in sync.
"""

import logging
import tempfile
from pathlib import Path
from typing import Any

import yaml

from src.config_sheet import get_config_tab_name, read_config_from_sheet

logger = logging.getLogger(__name__)


def sync_yaml_from_sheet(
    user_id: str,
    sheet_id: str,
    credentials_path: str,
    yaml_path: Path | None = None,
) -> bool:
    """Sync YAML config file from Google Sheet values.

    Reads config from Config tab and writes to YAML file.
    This makes the sheet the source of truth.

    Args:
        user_id: User identifier (e.g., "dana", "kim")
        sheet_id: Google Sheet ID
        credentials_path: Path to Google credentials
        yaml_path: Path to YAML file (default: config/users/<user_id>.yaml)

    Returns:
        True if sync was successful
    """
    if yaml_path is None:
        yaml_path = Path(__file__).parent.parent.parent / "config" / "users" / f"{user_id}.yaml"

    config_tab_name = get_config_tab_name(user_id)

    try:
        # Read config from sheet
        sheet_config = read_config_from_sheet(
            sheet_id,
            credentials_path,
            sheet_name=config_tab_name,
        )

        if not sheet_config:
            logger.warning(f"No config found in {config_tab_name}")
            return False

        # Read existing YAML to preserve structure
        if yaml_path.exists():
            with open(yaml_path) as f:
                yaml_data = yaml.safe_load(f) or {}
        else:
            yaml_data = {}

        # Update YAML data from sheet config
        yaml_data = _update_yaml_from_sheet(yaml_data, sheet_config)

        # Write atomically: temp file + rename (prevents corruption on crash)
        yaml_dir = yaml_path.parent
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=yaml_dir,
            suffix=".yaml.tmp",
            delete=False,
        ) as f:
            yaml.dump(yaml_data, f, default_flow_style=False, sort_keys=False)
            temp_path = Path(f.name)
        temp_path.rename(yaml_path)

        logger.info(f"Synced {len(sheet_config)} config values from {config_tab_name} to {yaml_path}")
        return True

    except Exception as e:
        logger.error(f"Failed to sync YAML from sheet: {e}")
        return False


def _update_yaml_from_sheet(yaml_data: dict[str, Any], sheet_config: dict[str, Any]) -> dict[str, Any]:
    """Update YAML data dict from sheet config values.

    Maps sheet config keys to YAML structure.

    Args:
        yaml_data: Existing YAML data dict
        sheet_config: Config values from sheet

    Returns:
        Updated YAML data dict
    """
    # Ensure nested dicts exist
    yaml_data.setdefault("budget", {})
    yaml_data.setdefault("size", {})
    yaml_data.setdefault("locations", {})
    yaml_data.setdefault("preferences", {})
    yaml_data.setdefault("scoring_weights", {})
    yaml_data.setdefault("commute_weights", {})
    yaml_data.setdefault("demographics_weights", {})
    yaml_data.setdefault("sheet", {})

    # Budget
    if sheet_config.get("budget_target") is not None:
        yaml_data["budget"]["target"] = sheet_config["budget_target"]
    if sheet_config.get("budget_max") is not None:
        yaml_data["budget"]["max"] = sheet_config["budget_max"]

    # Size
    if sheet_config.get("min_sqft") is not None:
        yaml_data["size"]["min_sqft"] = sheet_config["min_sqft"]
    if sheet_config.get("max_sqft") is not None:
        yaml_data["size"]["max_sqft"] = sheet_config["max_sqft"]

    # Locations
    if sheet_config.get("work_location"):
        yaml_data["locations"]["work"] = sheet_config["work_location"]
    if sheet_config.get("family_location"):
        yaml_data["locations"]["family"] = sheet_config["family_location"]
    if sheet_config.get("search_areas"):
        yaml_data["locations"]["search_areas"] = sheet_config["search_areas"]

    # Boolean preferences
    bool_keys = [
        "needs_dog_space",
        "quiet_preferred",
        "no_pets_preferred",
        "ev_charging_bonus",
        "no_smoking_required",
        "ac_required",
    ]
    for key in bool_keys:
        if key in sheet_config:
            yaml_data["preferences"][key] = sheet_config[key]

    # Scoring weights
    weight_keys = ["dog", "commute", "quiet", "value", "aesthetics", "size"]
    for wk in weight_keys:
        sheet_key = f"weight_{wk}"
        if sheet_config.get(sheet_key) is not None:
            yaml_data["scoring_weights"][wk] = sheet_config[sheet_key]

    # Commute destination weights
    commute_keys = ["work", "oakdale", "alex"]
    for ck in commute_keys:
        sheet_key = f"commute_weight_{ck}"
        if sheet_config.get(sheet_key) is not None:
            yaml_data["commute_weights"][ck] = sheet_config[sheet_key]

    # Demographics weights
    demo_keys = ["white", "asian", "hispanic", "black"]
    for dk in demo_keys:
        sheet_key = f"demographics_weight_{dk}"
        if sheet_config.get(sheet_key) is not None:
            yaml_data["demographics_weights"][dk] = sheet_config[sheet_key]

    # Hidden columns
    if sheet_config.get("hidden_columns"):
        yaml_data["sheet"]["hidden_columns"] = sheet_config["hidden_columns"]

    return yaml_data


def sync_all_users_yaml(
    sheet_id: str,
    credentials_path: str,
) -> dict[str, bool]:
    """Sync YAML for all users from their Config sheets.

    Args:
        sheet_id: Google Sheet ID
        credentials_path: Path to Google credentials

    Returns:
        Dict mapping user_id to sync success status
    """
    from src.user_config import list_users

    results = {}
    for user_id in list_users():
        results[user_id] = sync_yaml_from_sheet(
            user_id=user_id,
            sheet_id=sheet_id,
            credentials_path=credentials_path,
        )

    return results
