"""Google Sheets write operations."""

import logging

logger = logging.getLogger(__name__)


def _col_letter(n: int) -> str:
    """Convert column number (1-indexed) to Excel-style letter (A, B, ..., Z, AA, AB, ...)."""
    result = ""
    while n > 0:
        n, remainder = divmod(n - 1, 26)
        result = chr(65 + remainder) + result
    return result


class SheetWriter:
    """Handles write operations for Google Sheets."""

    def __init__(self, service, sheet, spreadsheet_id: str, sheet_name: str | None = None):
        """Initialize the writer.

        Args:
            service: Google Sheets API service.
            sheet: Spreadsheets resource (service.spreadsheets()).
            spreadsheet_id: ID of the spreadsheet.
            sheet_name: Name of specific sheet tab (None for first sheet).
        """
        self.service = service
        self.sheet = sheet
        self.spreadsheet_id = spreadsheet_id
        self.sheet_name = sheet_name

    def _range(self, range_str: str) -> str:
        """Prefix range with sheet name if specified."""
        if self.sheet_name:
            return f"'{self.sheet_name}'!{range_str}"
        return range_str

    def update_headers(self, headers: list[str]) -> None:
        """Update the header row.

        Clears the entire header row first to remove any stale headers
        beyond the new column set (e.g., "Dana Notes" left from a prior run).

        Args:
            headers: List of column names to set as row 1.
        """
        self.sheet.values().clear(
            spreadsheetId=self.spreadsheet_id,
            range=self._range("1:1"),
        ).execute()
        self.sheet.values().update(
            spreadsheetId=self.spreadsheet_id,
            range=self._range("A1"),
            valueInputOption="USER_ENTERED",
            body={"values": [headers]},
        ).execute()

    def write_all(self, headers: list[str], rows: list[list[str]]) -> None:
        """Write headers and all data rows at once.

        Args:
            headers: Column names for row 1.
            rows: Data rows (each is a list of cell values).
        """
        all_rows = [headers] + rows
        self.sheet.values().update(
            spreadsheetId=self.spreadsheet_id,
            range=self._range("A1"),
            valueInputOption="USER_ENTERED",
            body={"values": all_rows},
        ).execute()
        logger.info("Sheet update complete")

    def clear_data(self) -> None:
        """Clear all data rows (keep header)."""
        range_to_clear = self._range("A2:ZZ")
        self.service.spreadsheets().values().clear(
            spreadsheetId=self.spreadsheet_id, range=range_to_clear
        ).execute()

    def write_data_rows(self, columns: list[str], rows: list[list[str]]) -> int:
        """Write data rows starting at row 2.

        Args:
            columns: Column names (for calculating range).
            rows: Data rows to write.

        Returns:
            Number of rows written.
        """
        if not rows:
            return 0

        end_col = _col_letter(len(columns))
        range_to_write = self._range(f"A2:{end_col}{len(rows) + 1}")

        self.service.spreadsheets().values().update(
            spreadsheetId=self.spreadsheet_id,
            range=range_to_write,
            valueInputOption="USER_ENTERED",
            body={"values": rows},
        ).execute()

        logger.info(f"Updated {len(rows)} rows in sheet")
        return len(rows)
