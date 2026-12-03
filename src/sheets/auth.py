"""Google Sheets authentication module."""

from google.oauth2 import service_account
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def create_sheets_service(credentials_path: str):
    """Create an authenticated Google Sheets service.

    Args:
        credentials_path: Path to service account JSON credentials file.

    Returns:
        Tuple of (service, sheet) where service is the Sheets API service
        and sheet is the spreadsheets() resource.
    """
    creds = service_account.Credentials.from_service_account_file(
        credentials_path, scopes=SCOPES
    )
    service = build("sheets", "v4", credentials=creds)
    sheet = service.spreadsheets()
    return service, sheet
