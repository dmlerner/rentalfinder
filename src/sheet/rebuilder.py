"""Main rebuild orchestration and sheet writing.

This module contains the main rebuild functions that orchestrate
loading from database, writing to sheets, and applying formatting.
"""

import logging
from typing import Any

from config import get_config
from src.database import ListingDatabase as Database
from src.pipeline.image_phase import update_sheet_image_links
from src.sheet_formatting import (
    apply_column_formatting,
    apply_conditional_formatting,
    apply_dropdowns,
)
from src.sheets import DEFAULT_COLUMN_ORDER, SheetsClient

from .image_linker import _update_image_links_for_sheet

logger = logging.getLogger(__name__)



def rebuild_all_user_sheets(
    apply_formatting: bool = True,
) -> dict[str, dict[str, Any]]:
    """Rebuild sheets for all users defined in sheet_mappings.json.

    Each user's target cities and budget are loaded from their config.

    Args:
        apply_formatting: Apply conditional formatting and column widths

    Returns:
        Dict mapping user_id to their rebuild stats
    """
    from src.sheet_mappings import load_sheet_mappings

    config = get_config()
    db = Database()

    # Load all listings once
    listings = db.get_listings()
    logger.info(f"Loaded {len(listings)} listings from database")

    # Get all user mappings
    mappings = load_sheet_mappings()
    all_stats = {}

    for user_id, user_config in mappings.items():
        sheet_id = user_config["sheet_id"]
        logger.info(f"Rebuilding sheet for user: {user_id}")

        try:
            stats = rebuild_user_sheet(
                user_id=user_id,
                sheet_id=sheet_id,
                listings=listings,
                credentials_path=config.google_credentials_path,
                apply_formatting=apply_formatting,
            )
            all_stats[user_id] = stats
            logger.info(f"  {user_id}: {stats['rows_written']} rows written")
        except Exception as e:
            logger.error(f"  {user_id}: Failed - {e}")
            all_stats[user_id] = {"error": str(e)}

    return all_stats


def rebuild_user_sheet(
    user_id: str,
    sheet_id: str,
    listings: list[dict[str, Any]],
    credentials_path: str,
    apply_formatting: bool = True,
) -> dict[str, Any]:
    """Rebuild a single user's sheet.

    All scoring parameters (target cities, budget, weights) are loaded from
    the user's config (config/users/<user_id>.yaml).

    Args:
        user_id: User identifier (e.g., "dana", "alex", "kim")
        sheet_id: Google Sheets spreadsheet ID
        listings: List of listing dicts from database
        credentials_path: Path to Google credentials JSON
        apply_formatting: Apply conditional formatting and column widths

    Returns:
        Stats dict with row counts
    """
    from src.pipeline.output.row_builder import build_sheet_row_for_user
    from src.user_config import load_user_config

    # Load user config for budget, weights, commute destinations, etc.
    user_config = load_user_config(user_id)
    target_cities = user_config.search_areas
    max_budget = user_config.budget_max
    target_budget = user_config.budget_target or int(max_budget * 0.7)

    # Build rows for this user
    rows = []
    for listing in listings:
        try:
            row = build_sheet_row_for_user(
                listing=listing,
                user_analysis=None,
                user_id=user_id,
                max_budget=max_budget,
                target_budget=target_budget,
                target_cities=target_cities,
                scoring_weights=user_config.scoring_weights or None,
                commute_destinations=user_config.commute_destinations or None,
                commute_weights=user_config.commute_weights or None,
                demographics_weights=user_config.demographics_weights or None,
            )
            rows.append(row)
        except Exception as e:
            logger.warning(f"Error building row for listing: {e}")

    # Sort by score descending
    rows.sort(key=lambda x: float(x.get("Score") or 0), reverse=True)

    # Connect to user's sheet
    sheets = SheetsClient(sheet_id, credentials_path)

    # Get columns with user-specific notes column
    headers = DEFAULT_COLUMN_ORDER + [f"{user_id.capitalize()} Notes"]

    # Write data
    stats = sheets.update_from_rows(rows, headers)

    # Apply formatting
    if apply_formatting:
        sheet_id_num = sheets._get_sheet_id()
        apply_conditional_formatting(
            sheets.service, sheet_id, sheet_id_num, headers, len(rows)
        )
        apply_column_formatting(
            sheets.service, sheet_id, sheet_id_num, headers, len(rows)
        )
        apply_dropdowns(
            sheets.service, sheet_id, sheet_id_num, headers, len(rows)
        )

    return {
        "rows_written": len(rows),
        "formatting_applied": apply_formatting,
    }


def rebuild_sheet_from_db(
    user_id: str,
    sheet_name: str | None = None,
    apply_formatting: bool = True,
    apply_image_links: bool = True,
) -> dict[str, Any]:
    """
    Rebuild a sheet entirely from database state.

    All scoring parameters are loaded from the user's config.

    Args:
        user_id: User ID (required, e.g. "dana", "kim", "alex")
        sheet_name: Name of sheet to create/rebuild. If None, updates main sheet.
        apply_formatting: Apply conditional formatting and column widths
        apply_image_links: Update Images column with Drive folder links

    Returns:
        Stats dict with row counts and any issues
    """
    from src.sheet_mappings import load_sheet_mappings

    config = get_config()
    db = Database()

    # Get all listings from DB
    listings = db.get_listings()
    logger.info(f"Loaded {len(listings)} listings from database")

    # Resolve user's sheet
    mappings = load_sheet_mappings()
    if user_id not in mappings:
        raise ValueError(
            f"User '{user_id}' not found in sheet_mappings.json. "
            f"Available users: {list(mappings.keys())}"
        )

    if sheet_name:
        # Create/update a specific named sheet tab
        return _rebuild_to_named_sheet(
            sheet_name=sheet_name,
            listings=listings,
            apply_formatting=apply_formatting,
            apply_image_links=apply_image_links,
            config=config,
            user_id=user_id,
        )
    else:
        sheet_id = mappings[user_id]["sheet_id"]
        stats = rebuild_user_sheet(
            user_id=user_id,
            sheet_id=sheet_id,
            listings=listings,
            credentials_path=config.google_credentials_path,
            apply_formatting=apply_formatting,
        )

        if apply_image_links:
            image_stats = update_sheet_image_links(
                sheet_id, config.google_credentials_path
            )
            stats["image_links_updated"] = image_stats.get("updated", 0)

        return stats


def _rebuild_to_named_sheet(
    sheet_name: str,
    listings: list[dict[str, Any]],
    apply_formatting: bool,
    apply_image_links: bool,
    config,
    user_id: str,
) -> dict[str, Any]:
    """Rebuild to a specific named sheet tab within a user's spreadsheet.

    Args:
        sheet_name: Name of the sheet tab to rebuild
        listings: List of listing dicts from database
        apply_formatting: Whether to apply formatting
        apply_image_links: Whether to apply image links
        config: Application config object
        user_id: User ID for user-specific scoring

    Returns:
        Stats dict
    """
    from src.pipeline.output.row_builder import build_sheet_row_for_user
    from src.sheet_mappings import load_sheet_mappings
    from src.user_config import load_user_config

    # Load user config for budget, weights, etc.
    user_config = load_user_config(user_id)
    target_cities = user_config.search_areas
    max_budget = user_config.budget_max
    target_budget = user_config.budget_target or int(max_budget * 0.7)

    # Resolve which spreadsheet to write to
    mappings = load_sheet_mappings()
    spreadsheet_id = mappings[user_id]["sheet_id"]

    sheets = SheetsClient(spreadsheet_id, config.google_credentials_path, sheet_name)

    # Ensure sheet tab exists
    tab_id = _ensure_sheet_exists(sheets, sheet_name)

    # Build rows with user-specific scoring
    rows = []
    for listing in listings:
        try:
            row = build_sheet_row_for_user(
                listing=listing,
                user_analysis=None,
                user_id=user_id,
                max_budget=max_budget,
                target_budget=target_budget,
                target_cities=target_cities,
                scoring_weights=user_config.scoring_weights or None,
                commute_destinations=user_config.commute_destinations or None,
                commute_weights=user_config.commute_weights or None,
                demographics_weights=user_config.demographics_weights or None,
            )
            rows.append(row)
        except Exception as e:
            logger.warning(f"Error building row for listing: {e}")

    # Sort by score descending
    rows.sort(key=lambda x: float(x.get("Score") or 0), reverse=True)

    # Get columns (with user-specific notes column)
    headers = DEFAULT_COLUMN_ORDER + [f"{user_id.capitalize()} Notes"]

    # Write to sheet
    _write_sheet_data(sheets, sheet_name, headers, rows)
    logger.info(f"Wrote {len(rows)} rows to '{sheet_name}'")

    # Apply formatting
    if apply_formatting:
        _apply_all_formatting(sheets, sheet_name, tab_id, headers, len(rows))

    # Apply image links
    if apply_image_links:
        _update_image_links_for_sheet(sheets, sheet_name, config)

    return {
        "rows_written": len(rows),
        "formatting_applied": apply_formatting,
        "image_links_applied": apply_image_links,
    }


def _ensure_sheet_exists(sheets: SheetsClient, sheet_name: str) -> int:
    """Ensure a sheet with the given name exists, creating if needed.

    Args:
        sheets: SheetsClient instance
        sheet_name: Name of the sheet

    Returns:
        Sheet ID (numeric)
    """
    response = sheets.sheet.get(spreadsheetId=sheets.spreadsheet_id).execute()

    for sheet in response.get("sheets", []):
        if sheet["properties"]["title"] == sheet_name:
            # Clear existing sheet
            sheets.sheet.values().clear(
                spreadsheetId=sheets.spreadsheet_id, range=f"'{sheet_name}'!A:ZZ"
            ).execute()
            logger.info(f"Cleared existing sheet '{sheet_name}'")
            return sheet["properties"]["sheetId"]

    # Create new sheet
    request = {"addSheet": {"properties": {"title": sheet_name}}}
    result = sheets.sheet.batchUpdate(
        spreadsheetId=sheets.spreadsheet_id, body={"requests": [request]}
    ).execute()
    logger.info(f"Created new sheet '{sheet_name}'")

    return result["replies"][0]["addSheet"]["properties"]["sheetId"]


def _write_sheet_data(
    sheets: SheetsClient,
    sheet_name: str,
    headers: list[str],
    rows: list[dict[str, Any]],
) -> None:
    """Write headers and data to a sheet.

    Args:
        sheets: SheetsClient instance
        sheet_name: Name of the sheet
        headers: List of header names
        rows: List of row dicts
    """
    # Write headers
    sheets.sheet.values().update(
        spreadsheetId=sheets.spreadsheet_id,
        range=f"'{sheet_name}'!A1",
        valueInputOption="USER_ENTERED",
        body={"values": [headers]},
    ).execute()

    # Write data
    if rows:
        data = [[row.get(h, "") for h in headers] for row in rows]
        sheets.sheet.values().update(
            spreadsheetId=sheets.spreadsheet_id,
            range=f"'{sheet_name}'!A2",
            valueInputOption="USER_ENTERED",
            body={"values": data},
        ).execute()


def _apply_all_formatting(
    sheets: SheetsClient,
    sheet_name: str,
    sheet_id: int,
    headers: list[str],
    row_count: int,
    commute_columns: list[str] | None = None,
) -> None:
    """Apply all formatting to a sheet.

    Args:
        sheets: SheetsClient instance
        sheet_name: Name of the sheet
        sheet_id: Sheet ID (numeric)
        headers: List of headers
        row_count: Number of data rows
        commute_columns: Dynamic commute destination column names for gradient formatting
    """
    # Use existing formatting functions
    apply_conditional_formatting(
        sheets.service, sheets.spreadsheet_id, sheet_id, headers, row_count,
        commute_columns=commute_columns,
    )
    apply_column_formatting(
        sheets.service, sheets.spreadsheet_id, sheet_id, headers, row_count
    )
    apply_dropdowns(sheets.service, sheets.spreadsheet_id, sheet_id, headers, row_count)
    logger.info(f"Applied formatting to '{sheet_name}'")
