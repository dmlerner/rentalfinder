"""Google Sheets client subpackage.

This package provides a structured API for interacting with Google Sheets
for rental listings management.

Modules:
- auth: Authentication and service creation
- reader: Read operations (get headers, read all rows)
- writer: Write operations (update headers, write rows)
- client: Main SheetsClient class coordinating reader/writer

Usage:
    from src.sheets import SheetsClient, get_columns_for_user
    from src.sheets import DEFAULT_COLUMN_ORDER, MANAGED_COLUMNS

All code should import from this package (src.sheets).
"""

from src.sheets.auth import SCOPES, create_sheets_service
from src.sheets.client import (
    DEFAULT_COLUMN_ORDER,
    MANAGED_COLUMNS,
    SheetsClient,
    get_columns_for_user,
)
from src.sheets.reader import SheetReader
from src.sheets.writer import SheetWriter

__all__ = [
    # Main client
    "SheetsClient",
    "get_columns_for_user",
    # Constants
    "DEFAULT_COLUMN_ORDER",
    "MANAGED_COLUMNS",
    "SCOPES",
    # Auth
    "create_sheets_service",
    # Components (for advanced use)
    "SheetReader",
    "SheetWriter",
]
