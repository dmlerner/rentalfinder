# src/config/sheet_writer.py
"""Write user configuration to Google Sheets."""

import logging
from typing import Any

from src.config.sheet_reader import CONFIG_SCHEMA, DEFAULT_CLAUDE_PROMPTS
from src.user_config import UserConfig, factory_default_config

# Column layout for the Config tab — keep in sync with _build_config_rows
# and _format_config_columns.
COL_SETTING = 0     # A
COL_VALUE = 1       # B  (user-overridable)
COL_DEFAULT = 2     # C  (read-only reference)
COL_DESCRIPTION = 3 # D

logger = logging.getLogger(__name__)


def _get_sheets_service(credentials_path: str):
    """Create and return Google Sheets API service."""
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds = service_account.Credentials.from_service_account_file(
        credentials_path, scopes=["https://www.googleapis.com/auth/spreadsheets"]
    )
    return build("sheets", "v4", credentials=creds)


def _get_config_value(user_config: UserConfig, key: str) -> Any:
    """Get a config value from UserConfig by key."""
    # Handle weight keys specially
    if key.startswith("weight_"):
        weight_name = key.replace("weight_", "")
        return user_config.scoring_weights.get(weight_name, 0.0)

    # Handle commute weight keys
    if key.startswith("commute_weight_"):
        dest_name = key.replace("commute_weight_", "")
        return user_config.commute_weights.get(dest_name, 0.0)

    # Handle demographics weight keys
    if key.startswith("demographics_weight_"):
        race_name = key.replace("demographics_weight_", "")
        return user_config.demographics_weights.get(race_name, 0.0)

    # Handle Claude prompt keys (not in UserConfig, use defaults)
    if key.startswith("claude_"):
        return DEFAULT_CLAUDE_PROMPTS.get(key, "")

    # Map key to UserConfig attribute
    attr_map = {
        "name": "name",
        "email": "email",
        "listing_mode": "listing_mode",
        "description": None,  # DB-only field, not in UserConfig
        "budget_target": "budget_target",
        "budget_max": "budget_max",
        "min_sqft": "min_sqft",
        "max_sqft": "max_sqft",
        "work_location": "work_location",
        "family_location": "family_location",
        "search_areas": "search_areas",
        "needs_dog_space": "needs_dog_space",
        "quiet_preferred": "quiet_preferred",
        "no_pets_preferred": "no_pets_preferred",
        "ev_charging_bonus": "ev_charging_bonus",
        "no_smoking_required": "no_smoking_required",
        "ac_required": "ac_required",
        "include_sold_comps": "include_sold_comps",
        "sold_lookback": "sold_lookback",
        "sfh_only": "sfh_only",
        "hidden_columns": "sheet_hidden_columns",
    }

    attr = attr_map.get(key)
    if attr:
        return getattr(user_config, attr, None)
    return None


def _ensure_config_sheet_exists(service, spreadsheet_id: str, sheet_name: str) -> None:
    """Create the config sheet if it doesn't exist."""
    sheet_metadata = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    sheet_names = [s["properties"]["title"] for s in sheet_metadata["sheets"]]

    if sheet_name not in sheet_names:
        service.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"requests": [{"addSheet": {"properties": {"title": sheet_name}}}]},
        ).execute()
        logger.info(f"Created '{sheet_name}' tab in spreadsheet")


def _format_config_value(value: Any, val_type: str) -> str:
    """Render a config value for the Sheet using the schema's type tag."""
    if val_type == "list" and isinstance(value, list):
        return ", ".join(value)
    if val_type == "bool":
        return "true" if value else "false"
    if value is None:
        return ""
    return str(value)


def _build_config_rows(user_config: UserConfig) -> list[list[str]]:
    """Build rows from config schema, showing user value AND factory default.

    Columns: Setting, Value, Default, Description.

    The Default column gives users (a) a visible reference for "what does the
    pipeline use if I leave this blank?" and (b) a comparison target for the
    green/red diff conditional formatting applied by _apply_diff_formatting.
    """
    defaults = factory_default_config()
    rows = [["Setting", "Value", "Default", "Description"]]

    for key, (display_name, val_type, description) in CONFIG_SCHEMA.items():
        value = _get_config_value(user_config, key)
        default = _get_config_value(defaults, key)
        rows.append([
            display_name,
            _format_config_value(value, val_type),
            _format_config_value(default, val_type),
            description,
        ])

    return rows


# Schema types that meaningfully support a numeric comparison for the diff
# conditional-formatting rule. Booleans / strings / lists render no color.
_NUMERIC_VAL_TYPES = frozenset({"int", "float"})


def _config_numeric_row_offsets() -> list[int]:
    """1-based row indices (relative to header) of numeric Config rows.

    Row 1 in the sheet is the header; CONFIG_SCHEMA[0] lives at sheet row 2.
    Returns the integer row numbers (2, 3, ...) for rows that should get the
    green/red diff formatting.
    """
    offsets: list[int] = []
    for i, (_key, (_name, val_type, _desc)) in enumerate(CONFIG_SCHEMA.items()):
        if val_type in _NUMERIC_VAL_TYPES:
            offsets.append(i + 2)  # +1 for header, +1 because i is 0-based
    return offsets


def _get_sheet_id(service, spreadsheet_id: str, sheet_name: str) -> int | None:
    """Get the sheet ID for a named sheet."""
    sheet_metadata = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    for s in sheet_metadata["sheets"]:
        if s["properties"]["title"] == sheet_name:
            return s["properties"]["sheetId"]
    return None


def _format_config_columns(service, spreadsheet_id: str, sheet_id: int) -> None:
    """Set column widths for the config sheet."""
    column_widths = [
        (COL_SETTING, COL_SETTING + 1, 180),       # A: Setting
        (COL_VALUE, COL_VALUE + 1, 200),           # B: Value (user-edit)
        (COL_DEFAULT, COL_DEFAULT + 1, 140),       # C: Default (read-only ref)
        (COL_DESCRIPTION, COL_DESCRIPTION + 1, 380),  # D: Description
    ]

    requests = []
    for start_idx, end_idx, width in column_widths:
        requests.append(
            {
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": sheet_id,
                        "dimension": "COLUMNS",
                        "startIndex": start_idx,
                        "endIndex": end_idx,
                    },
                    "properties": {"pixelSize": width},
                    "fields": "pixelSize",
                }
            }
        )

    service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id, body={"requests": requests}
    ).execute()


def _clear_existing_conditional_formatting(service, spreadsheet_id: str, sheet_id: int) -> None:
    """Delete any existing conditional-format rules on the Config tab before re-adding."""
    sheet_meta = (
        service.spreadsheets()
        .get(spreadsheetId=spreadsheet_id, ranges=[], includeGridData=False)
        .execute()
    )
    for s in sheet_meta.get("sheets", []):
        if s["properties"]["sheetId"] != sheet_id:
            continue
        rules = s.get("conditionalFormats", [])
        # Delete in reverse so indices stay valid.
        delete_reqs = [
            {"deleteConditionalFormatRule": {"sheetId": sheet_id, "index": i}}
            for i in range(len(rules) - 1, -1, -1)
        ]
        if delete_reqs:
            service.spreadsheets().batchUpdate(
                spreadsheetId=spreadsheet_id, body={"requests": delete_reqs}
            ).execute()
        return


def _apply_diff_formatting(service, spreadsheet_id: str, sheet_id: int) -> None:
    """Color Value cells green when greater than Default, red when smaller.

    Uses Sheets conditional-formatting with a custom formula per numeric row.
    Boolean/string/list rows get no rule (comparison is not meaningful).
    """
    _clear_existing_conditional_formatting(service, spreadsheet_id, sheet_id)

    requests: list[dict] = []
    for row in _config_numeric_row_offsets():
        value_cell = f"$B${row}"
        default_cell = f"$C${row}"
        # NUMBER coercion handles the case where a user types "100" as text;
        # GT/LT operate on numeric values.
        green_formula = f"=N({value_cell})>N({default_cell})"
        red_formula = f"=N({value_cell})<N({default_cell})"
        rng = {
            "sheetId": sheet_id,
            "startRowIndex": row - 1,
            "endRowIndex": row,
            "startColumnIndex": COL_VALUE,
            "endColumnIndex": COL_VALUE + 1,
        }
        # GREATER → green
        requests.append({
            "addConditionalFormatRule": {
                "rule": {
                    "ranges": [rng],
                    "booleanRule": {
                        "condition": {
                            "type": "CUSTOM_FORMULA",
                            "values": [{"userEnteredValue": green_formula}],
                        },
                        "format": {
                            "backgroundColor": {"red": 0.78, "green": 0.93, "blue": 0.78},
                        },
                    },
                },
                "index": 0,
            }
        })
        # LESS → red
        requests.append({
            "addConditionalFormatRule": {
                "rule": {
                    "ranges": [rng],
                    "booleanRule": {
                        "condition": {
                            "type": "CUSTOM_FORMULA",
                            "values": [{"userEnteredValue": red_formula}],
                        },
                        "format": {
                            "backgroundColor": {"red": 0.96, "green": 0.80, "blue": 0.80},
                        },
                    },
                },
                "index": 0,
            }
        })

    if requests:
        service.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id, body={"requests": requests}
        ).execute()


def write_config_to_sheet(
    spreadsheet_id: str,
    credentials_path: str,
    user_config: UserConfig,
    sheet_name: str = "Config",
) -> None:
    """Write user configuration to a Google Sheet tab.

    Creates the Config tab if it doesn't exist, then writes all
    config values in a two-column format (name, value).

    Args:
        spreadsheet_id: Google Sheets ID
        credentials_path: Path to service account credentials
        user_config: UserConfig to write
        sheet_name: Name of the config tab (default: "Config")
    """
    service = _get_sheets_service(credentials_path)

    _ensure_config_sheet_exists(service, spreadsheet_id, sheet_name)

    rows = _build_config_rows(user_config)

    range_name = f"'{sheet_name}'!A1:D{len(rows)}"
    service.spreadsheets().values().update(
        spreadsheetId=spreadsheet_id,
        range=range_name,
        valueInputOption="USER_ENTERED",
        body={"values": rows},
    ).execute()

    sheet_id = _get_sheet_id(service, spreadsheet_id, sheet_name)
    if sheet_id is not None:
        _format_config_columns(service, spreadsheet_id, sheet_id)
        _apply_diff_formatting(service, spreadsheet_id, sheet_id)

    logger.info(f"Wrote {len(rows) - 1} config values to '{sheet_name}' tab")
