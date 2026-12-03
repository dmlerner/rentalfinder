"""Image linking functionality for sheet rebuilds.

This module contains functions for linking Drive image folders to sheet cells
during rebuilds.
"""

import logging
import re
from typing import Any

from google.oauth2 import service_account
from googleapiclient.discovery import build

from src.pipeline.image_phase import _sanitize_folder_name
from src.sheets import SheetsClient

logger = logging.getLogger(__name__)


def _get_drive_image_folders(config) -> dict[str, str]:
    """Get mapping of folder names to Drive URLs from images folder.

    Args:
        config: Application config object

    Returns:
        Dict mapping folder names to Drive web view URLs
    """
    creds = service_account.Credentials.from_service_account_file(
        config.google_credentials_path,
        scopes=["https://www.googleapis.com/auth/drive.readonly"],
    )
    drive = build("drive", "v3", credentials=creds)

    results = (
        drive.files()
        .list(
            q="name='images' and mimeType='application/vnd.google-apps.folder'",
            fields="files(id, name)",
        )
        .execute()
    )

    if not results.get("files"):
        logger.warning("'images' folder not found in Drive")
        return {}

    images_folder_id = results["files"][0]["id"]

    results = (
        drive.files()
        .list(
            q=f"'{images_folder_id}' in parents and mimeType='application/vnd.google-apps.folder'",
            fields="files(id, name, webViewLink)",
            pageSize=1000,
        )
        .execute()
    )

    folders = {f["name"]: f["webViewLink"] for f in results.get("files", [])}
    logger.info(f"Found {len(folders)} image folders in Drive")
    return folders


def _get_sheet_image_column_info(
    sheets: SheetsClient,
    sheet_name: str,
) -> tuple | None:
    """Get sheet data and column indices for image link updates.

    Args:
        sheets: SheetsClient instance
        sheet_name: Name of the sheet

    Returns:
        Tuple of (values, images_idx, address_idx, city_idx) or None if missing columns
    """
    result = (
        sheets.sheet.values()
        .get(
            spreadsheetId=sheets.spreadsheet_id,
            range=f"'{sheet_name}'!A:ZZ",
            valueRenderOption="FORMULA",
        )
        .execute()
    )

    values = result.get("values", [])
    if not values:
        return None

    headers = values[0]
    required_cols = ["Images", "Address", "City"]
    if not all(col in headers for col in required_cols):
        logger.warning("Missing required columns for image links")
        return None

    return (
        values,
        headers.index("Images"),
        headers.index("Address"),
        headers.index("City"),
    )


def _col_letter(n: int) -> str:
    """Convert column number (1-indexed) to Excel-style letter (A, B, ..., Z, AA, AB, ...).

    Args:
        n: Column number (1-indexed)

    Returns:
        Column letter(s)
    """
    result = ""
    while n > 0:
        n, remainder = divmod(n - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _build_image_link_updates(
    values: list[list[str]],
    headers: list[str],
    images_idx: int,
    address_idx: int,
    city_idx: int,
    folders: dict[str, str],
    sheet_name: str,
) -> list[dict[str, Any]]:
    """Build image link updates for batch update.

    Args:
        values: Sheet values (including header row)
        headers: List of headers
        images_idx: Index of Images column
        address_idx: Index of Address column
        city_idx: Index of City column
        folders: Dict mapping folder names to Drive URLs
        sheet_name: Name of the sheet

    Returns:
        List of update dicts for batchUpdate
    """
    updates = []

    for row_num, row in enumerate(values[1:], start=2):
        if len(row) <= max(address_idx, city_idx):
            continue

        address = row[address_idx] if len(row) > address_idx else ""
        city = row[city_idx] if len(row) > city_idx else ""

        # Extract address from HYPERLINK formula if present
        if address.startswith("=HYPERLINK"):
            match = re.search(r',\s*"([^"]+)"\s*\)', address)
            if match:
                address = match.group(1)

        # Use same folder naming as image_phase
        folder_name = _sanitize_folder_name(address, city)

        # Handle undisclosed addresses shown as "(City)"
        if address.startswith("(") and address.endswith(")") and city:
            folder_name = f"(Undisclosed Address), {city}"

        if folder_name in folders:
            link = f'=HYPERLINK("{folders[folder_name]}", "folder icon")'
            col_letter = _col_letter(images_idx + 1)
            updates.append(
                {"range": f"'{sheet_name}'!{col_letter}{row_num}", "values": [[link]]}
            )

    return updates


def _update_image_links_for_sheet(
    sheets: SheetsClient,
    sheet_name: str,
    config,
) -> None:
    """Update image links in a sheet.

    Uses the same approach as update_sheet_image_links but targets a specific sheet.

    Args:
        sheets: SheetsClient instance
        sheet_name: Name of the sheet
        config: Application config object
    """
    folders = _get_drive_image_folders(config)
    if not folders:
        return

    column_info = _get_sheet_image_column_info(sheets, sheet_name)
    if not column_info:
        return

    values, images_idx, address_idx, city_idx = column_info

    updates = _build_image_link_updates(
        values, values[0], images_idx, address_idx, city_idx, folders, sheet_name
    )

    if updates:
        sheets.sheet.values().batchUpdate(
            spreadsheetId=sheets.spreadsheet_id,
            body={"valueInputOption": "USER_ENTERED", "data": updates},
        ).execute()
        logger.info(f"Updated {len(updates)} image links in '{sheet_name}'")
