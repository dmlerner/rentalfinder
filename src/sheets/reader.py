"""Google Sheets read operations."""

import logging

logger = logging.getLogger(__name__)


class SheetReader:
    """Handles read operations for Google Sheets."""

    def __init__(self, service, sheet, spreadsheet_id: str, sheet_name: str | None = None):
        """Initialize the reader.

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

    def get_sheet_id(self) -> int:
        """Get the sheet ID for the current sheet."""
        sheet_metadata = self.sheet.get(spreadsheetId=self.spreadsheet_id).execute()
        for sheet_data in sheet_metadata["sheets"]:
            props = sheet_data["properties"]
            if self.sheet_name:
                if props["title"] == self.sheet_name:
                    return props["sheetId"]
            else:
                # Return first sheet if no name specified
                return props["sheetId"]
        raise ValueError(f"Sheet '{self.sheet_name}' not found")

    def get_sheet_data(self) -> dict:
        """Get the sheet data (metadata + conditionalFormats etc) for the current sheet."""
        sheet_metadata = self.sheet.get(spreadsheetId=self.spreadsheet_id).execute()
        for sheet_data in sheet_metadata["sheets"]:
            props = sheet_data["properties"]
            if self.sheet_name:
                if props["title"] == self.sheet_name:
                    return sheet_data
            else:
                return sheet_data
        raise ValueError(f"Sheet '{self.sheet_name}' not found")

    def get_headers(self) -> list[str]:
        """Get current headers from sheet (row 1)."""
        result = (
            self.sheet.values()
            .get(spreadsheetId=self.spreadsheet_id, range=self._range("1:1"))
            .execute()
        )
        return result.get("values", [[]])[0]

    def read_all_raw(self) -> list[list[str]]:
        """Read all values from sheet as raw 2D array.

        Returns:
            List of rows, where each row is a list of cell values.
            First row is headers.
        """
        result = (
            self.sheet.values()
            .get(
                spreadsheetId=self.spreadsheet_id,
                range=self._range("A:ZZ"),  # Wide range to capture any columns
            )
            .execute()
        )
        return result.get("values", [])

    def read_all(self) -> tuple[list[str], list[dict], dict[str, int]]:
        """Read all rows, returning headers, data dicts, and URL index.

        Returns:
            Tuple of:
            - headers: List of column names
            - rows: List of dicts with all columns
            - url_to_row: Dict mapping URL to row index (0-indexed in data list)
        """
        values = self.read_all_raw()

        if not values:
            return [], [], {}

        headers = values[0]
        rows = []
        url_to_row = {}

        for i, row in enumerate(values[1:]):
            # Pad row to match headers length
            row_padded = row + [""] * (len(headers) - len(row))
            row_dict = dict(zip(headers, row_padded))
            rows.append(row_dict)
            if row_dict.get("URL"):
                url_to_row[row_dict["URL"]] = i  # 0-indexed in data list

        return headers, rows, url_to_row
