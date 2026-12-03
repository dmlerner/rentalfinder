"""Initializes sheet tabs for user spreadsheets."""

import logging
from src.sheets.auth import create_sheets_service

logger = logging.getLogger(__name__)

# Required tabs for each user spreadsheet
REQUIRED_TABS = ["Listings", "Config", "Golden"]


def ensure_sheet_tabs_exist(
    spreadsheet_id: str,
    credentials_path: str,
) -> list[str]:
    """Ensure all required tabs exist in the spreadsheet.

    Args:
        spreadsheet_id: Google Sheets spreadsheet ID
        credentials_path: Path to credentials JSON file

    Returns:
        List of tabs that were created
    """
    service, sheet = create_sheets_service(credentials_path)

    # Get existing tabs
    metadata = sheet.get(spreadsheetId=spreadsheet_id).execute()
    existing_tabs = {
        s["properties"]["title"]
        for s in metadata.get("sheets", [])
    }

    # Find missing tabs
    missing = [tab for tab in REQUIRED_TABS if tab not in existing_tabs]

    if not missing:
        logger.info(f"All required tabs exist in {spreadsheet_id}")
        return []

    # Create missing tabs
    requests = [
        {"addSheet": {"properties": {"title": tab}}}
        for tab in missing
    ]

    sheet.batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={"requests": requests}
    ).execute()

    logger.info(f"Created tabs in {spreadsheet_id}: {missing}")
    return missing


def initialize_all_user_sheets(credentials_path: str) -> dict[str, list[str]]:
    """Initialize tabs for all user spreadsheets.

    Args:
        credentials_path: Path to credentials JSON file

    Returns:
        Dict mapping user_id to list of created tabs
    """
    from src.sheet_mappings import load_sheet_mappings

    results = {}
    mappings = load_sheet_mappings()

    for user_id, config in mappings.items():
        sheet_id = config["sheet_id"]
        try:
            created = ensure_sheet_tabs_exist(sheet_id, credentials_path)
            results[user_id] = created
        except Exception as e:
            logger.error(f"Failed to initialize {user_id}'s sheet: {e}")
            results[user_id] = []

    return results
