# src/config/sheet_reader.py
"""Read user configuration from Google Sheets."""

import copy
import logging
from typing import Any

from src.user_config import DEFAULT_DEMOGRAPHICS_WEIGHTS, UserConfig

logger = logging.getLogger(__name__)

# Config key -> (display name, type, description)
# Types: 'int', 'float', 'bool', 'str', 'list', 'text'
CONFIG_SCHEMA = {
    # Identity
    "name": ("Name", "str", "Display name for this user"),
    "email": ("Email", "str", "Email address for weekly report"),
    "listing_mode": ("Listing Mode", "str", "Search mode: 'rent', 'buy', or 'sold'"),
    "include_sold_comps": (
        "Include Sold Comps",
        "bool",
        "When True, also scrape recently-sold comparables in your search zips.",
    ),
    "sold_lookback": (
        "Sold Lookback",
        "str",
        "How far back to search sold comps: 1m / 3m / 6m / 1y / 2y / 3y (default 3m).",
    ),
    "description": (
        "Search Description",
        "text",
        "Free-text description of what you're looking for. "
        "Used by Claude to discover relevant zip codes for your search.",
    ),
    # Budget
    "budget_target": ("Budget Target ($)", "int", "Target monthly rent"),
    "budget_max": ("Budget Max ($)", "int", "Maximum monthly rent"),
    # Size
    "min_sqft": ("Min Sqft", "int", "Minimum square footage"),
    "max_sqft": ("Max Sqft", "int", "Maximum square footage"),
    "sfh_only": (
        "SFH Only",
        "bool",
        "When True, only SINGLE_FAMILY listings pass eligibility "
        "(drops CONDO / TOWNHOUSE / LOT / MANUFACTURED / APARTMENT / MULTI_FAMILY).",
    ),
    # Locations
    "work_location": ("Work Location", "str", "Work address for commute calculation"),
    "family_location": (
        "Family Location",
        "str",
        "Family address for commute calculation",
    ),
    "search_areas": (
        "Search Areas",
        "list",
        "Comma-separated list of cities to search",
    ),
    # Preferences (booleans)
    "needs_dog_space": (
        "Needs Dog Space",
        "bool",
        "Prioritize dog-friendly outdoor space",
    ),
    "quiet_preferred": ("Quiet Preferred", "bool", "Prioritize quiet neighborhoods"),
    "no_pets_preferred": (
        "No Pets Preferred",
        "bool",
        "Prefer buildings with no-pets policies",
    ),
    "ev_charging_bonus": (
        "EV Charging Bonus",
        "bool",
        "Bonus for EV charging availability",
    ),
    "no_smoking_required": (
        "No Smoking Required",
        "bool",
        "Require no-smoking building",
    ),
    "ac_required": ("AC Required", "bool", "Require air conditioning"),
    # Scoring weights
    "weight_dog": ("Weight: Dog", "float", "Scoring weight for dog-friendliness (0-1)"),
    "weight_commute": (
        "Weight: Commute",
        "float",
        "Scoring weight for commute time (0-1)",
    ),
    "weight_quiet": (
        "Weight: Quiet",
        "float",
        "Scoring weight for quiet neighborhood (0-1)",
    ),
    "weight_value": ("Weight: Value", "float", "Scoring weight for price/value (0-1)"),
    "weight_aesthetics": (
        "Weight: Aesthetics",
        "float",
        "Scoring weight for appearance (0-1)",
    ),
    "weight_size": ("Weight: Size", "float", "Scoring weight for size (0-1)"),
    "weight_price": ("Weight: Price", "float", "Scoring weight for price attractiveness (0-1)"),
    "weight_demographics": ("Weight: Demographics", "float", "Scoring weight for demographics (0-1)"),
    # Commute destination weights (how to split the commute score)
    "commute_weight_work": (
        "Commute Weight: Work",
        "float",
        "Weight for work commute within commute score (0-1)",
    ),
    "commute_weight_oakdale": (
        "Commute Weight: Oakdale",
        "float",
        "Weight for Oakdale commute within commute score (0-1)",
    ),
    "commute_weight_alex": (
        "Commute Weight: Alex",
        "float",
        "Weight for Alex/Pine hills commute within commute score (0-1)",
    ),
    # Sheet customization
    "hidden_columns": ("Hidden Columns", "list", "Comma-separated columns to hide"),
    # Demographics weights (per-race scoring within demographics score)
    "demographics_weight_white": (
        "Demographics: White Weight",
        "float",
        "Weight for white % in demographics score (default 1.0)",
    ),
    "demographics_weight_asian": (
        "Demographics: Asian Weight",
        "float",
        "Weight for asian % in demographics score (default 0.5)",
    ),
    "demographics_weight_hispanic": (
        "Demographics: Hispanic Weight",
        "float",
        "Weight for hispanic % in demographics score (default -0.2)",
    ),
    "demographics_weight_black": (
        "Demographics: Black Weight",
        "float",
        "Weight for black % in demographics score (default -2.0)",
    ),
    # Claude prompts (freeform text)
    "claude_dog_prompt": (
        "Claude: Dog Analysis",
        "text",
        "Instructions for Claude when analyzing dog-friendliness. "
        "Example: 'Look for fenced yards, nearby parks, pet deposits, breed restrictions.'",
    ),
    "claude_aesthetics_prompt": (
        "Claude: Aesthetics",
        "text",
        "Instructions for Claude when rating aesthetics. "
        "Example: 'Value natural light, modern appliances, clean condition.'",
    ),
    "claude_scam_prompt": (
        "Claude: Scam Detection",
        "text",
        "Instructions for Claude when detecting scams. "
        "Example: 'Flag prices too good to be true, wire transfer requests, missing photos.'",
    ),
}

# Default Claude prompts
DEFAULT_CLAUDE_PROMPTS = {
    "claude_dog_prompt": (
        "Evaluate dog-friendliness based on: "
        "1) Fenced yard or private outdoor space "
        "2) Nearby parks or trails within walking distance "
        "3) Pet policy (deposits, breed restrictions) "
        "4) Neighborhood walkability for dogs "
        "Score 5 = fenced yard on property, 1 = no outdoor space and strict pet limits"
    ),
    "claude_aesthetics_prompt": (
        "Rate aesthetics based on photos showing: "
        "1) Natural light and window quality "
        "2) Kitchen/bathroom condition and updates "
        "3) Overall cleanliness and maintenance "
        "4) Flooring and finishes "
        "Score 5 = recently updated and well-maintained, 1 = needs significant work"
    ),
    "claude_scam_prompt": (
        "Flag potential scams: "
        "1) Price significantly below market (>30% under) "
        "2) Requests for wire transfer or Bitcoin "
        "3) Owner 'out of country' or can't show in person "
        "4) Stock photos or photos from other listings "
        "5) Urgency pressure or too-good-to-be-true claims"
    ),
}


def _parse_value(value_str: str, val_type: str) -> Any:
    """Parse a string value to the appropriate type."""
    if not value_str:
        return None if val_type != "bool" else False

    if val_type == "int":
        try:
            return int(float(value_str.replace(",", "").replace("$", "")))
        except ValueError:
            return None
    elif val_type == "float":
        try:
            return float(value_str)
        except ValueError:
            return None
    elif val_type == "bool":
        return value_str.lower() in ("true", "yes", "1", "on")
    elif val_type == "list":
        return [s.strip() for s in value_str.split(",") if s.strip()]
    else:  # str or text
        return value_str


def read_config_from_sheet(
    spreadsheet_id: str,
    credentials_path: str,
    sheet_name: str = "Config",
) -> dict[str, Any]:
    """Read user configuration from a Google Sheet tab.

    Args:
        spreadsheet_id: Google Sheets ID
        credentials_path: Path to service account credentials
        sheet_name: Name of the config tab (default: "Config")

    Returns:
        Dict mapping config keys to values
    """
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds = service_account.Credentials.from_service_account_file(
        credentials_path,
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    service = build("sheets", "v4", credentials=creds)

    try:
        result = (
            service.spreadsheets()
            .values()
            .get(spreadsheetId=spreadsheet_id, range=f"'{sheet_name}'!A:B")
            .execute()
        )
    except Exception as e:
        logger.warning(f"Could not read config sheet '{sheet_name}': {e}")
        return {}

    rows = result.get("values", [])
    if len(rows) < 2:
        return {}

    # Build reverse mapping: display name -> key
    display_to_key = {v[0]: k for k, v in CONFIG_SCHEMA.items()}

    config = {}
    for row in rows[1:]:  # Skip header
        if len(row) < 2:
            continue
        display_name = row[0].strip()
        value_str = row[1].strip() if len(row) > 1 else ""

        key = display_to_key.get(display_name)
        if not key:
            continue

        # Empty cell = "use the factory default for this field". Skipping the
        # key here means merge_config_from_sheet will leave user_config's
        # default value (the dataclass factory default already populated by
        # the YAML loader) untouched.
        if value_str == "":
            continue

        _, val_type, _ = CONFIG_SCHEMA[key]
        config[key] = _parse_value(value_str, val_type)

    return config


def merge_config_from_sheet(
    user_config: UserConfig,
    sheet_config: dict[str, Any],
) -> UserConfig:
    """Merge sheet config values into UserConfig.

    Sheet values override YAML values where present and non-empty.

    Args:
        user_config: Base UserConfig from YAML
        sheet_config: Config dict from read_config_from_sheet

    Returns:
        New UserConfig with merged values
    """
    # Create a copy to avoid mutating original
    merged = copy.deepcopy(user_config)

    # Identity fields
    if sheet_config.get("name"):
        merged.name = sheet_config["name"]
    if sheet_config.get("email"):
        merged.email = sheet_config["email"]
    if sheet_config.get("listing_mode"):
        merged.listing_mode = sheet_config["listing_mode"]

    # Simple fields
    if sheet_config.get("budget_target"):
        merged.budget_target = sheet_config["budget_target"]
    if sheet_config.get("budget_max"):
        merged.budget_max = sheet_config["budget_max"]
    if sheet_config.get("min_sqft"):
        merged.min_sqft = sheet_config["min_sqft"]
    if sheet_config.get("max_sqft"):
        merged.max_sqft = sheet_config["max_sqft"]

    # Locations
    if sheet_config.get("work_location"):
        merged.work_location = sheet_config["work_location"]
    if sheet_config.get("family_location"):
        merged.family_location = sheet_config["family_location"]
    if sheet_config.get("search_areas"):
        merged.search_areas = sheet_config["search_areas"]

    # Boolean preferences
    for key in [
        "needs_dog_space",
        "quiet_preferred",
        "no_pets_preferred",
        "ev_charging_bonus",
        "no_smoking_required",
        "ac_required",
        "include_sold_comps",
        "sfh_only",
    ]:
        if key in sheet_config:
            setattr(merged, key, sheet_config[key])

    # Sold-comp lookback window (string)
    if sheet_config.get("sold_lookback"):
        merged.sold_lookback = sheet_config["sold_lookback"]

    # Scoring weights
    weight_keys = ["dog", "commute", "quiet", "value", "aesthetics", "size", "price", "demographics"]
    for wk in weight_keys:
        sheet_key = f"weight_{wk}"
        if sheet_config.get(sheet_key) is not None:
            merged.scoring_weights[wk] = sheet_config[sheet_key]

    # Commute destination weights
    commute_weight_keys = ["work", "oakdale", "alex"]
    for cwk in commute_weight_keys:
        sheet_key = f"commute_weight_{cwk}"
        if sheet_config.get(sheet_key) is not None:
            merged.commute_weights[cwk] = sheet_config[sheet_key]

    # Hidden columns
    if sheet_config.get("hidden_columns"):
        merged.sheet_hidden_columns = sheet_config["hidden_columns"]

    # Demographics weights (per-race scoring)
    demo_weight_keys = ["white", "asian", "hispanic", "black"]
    for dwk in demo_weight_keys:
        sheet_key = f"demographics_weight_{dwk}"
        if sheet_config.get(sheet_key) is not None:
            merged.demographics_weights[dwk] = sheet_config[sheet_key]

    return merged


def get_claude_prompts(sheet_config: dict[str, Any]) -> dict[str, str]:
    """Extract Claude prompts from sheet config, with defaults.

    Returns:
        Dict with keys: dog_prompt, aesthetics_prompt, scam_prompt
    """
    prompts = {}

    for key, default in DEFAULT_CLAUDE_PROMPTS.items():
        sheet_value = sheet_config.get(key, "").strip()
        # claude_dog_prompt -> dog_prompt, etc.
        prompt_key = key.replace("claude_", "")
        prompts[prompt_key] = sheet_value if sheet_value else default

    return prompts
