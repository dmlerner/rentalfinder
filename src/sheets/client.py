"""Core SheetsClient class - coordinates reader/writer for Google Sheets operations."""

import logging
import re
from typing import Any

from src.sheet_formatting import (
    apply_column_formatting as _apply_column_formatting,
)
from src.sheet_formatting import (
    apply_conditional_formatting as _apply_conditional_formatting,
)
from src.sheet_formatting import (
    apply_dropdowns as _apply_dropdowns,
)
from src.sheets.auth import create_sheets_service
from src.sheets.reader import SheetReader
from src.sheets.writer import SheetWriter

logger = logging.getLogger(__name__)

# Default column order grouped logically:
# Identity | Location | Basics | Scores | Distance | Demographics | Property | Utilities | Contact/Meta
DEFAULT_COLUMN_ORDER = [
    # Identity
    "Address", "Rating", "State", "URL",
    # Location
    "City", "Zip",
    # Basics (from Zillow)
    "$", "Eff$", "Bed", "Bath", "Sqft",
    # Scores (1-100 sub-scores + overall)
    # `AI` flags whether Claude has analyzed this listing yet — Look/Dog default
    # to 50 when missing, so the column distinguishes "Claude said 50" from
    # "no Claude analysis yet". Filled by row_builder from listings.analyzed_by.
    "Dog", "Look", "Value", "$Score", "Size", "Cmte", "Quiet", "Demo", "Schools", "Score", "AI",
    # Distance (static defaults; dynamic per-user destinations inserted after Score)
    "Work", "Oakdale", "Alex",
    # Demographics
    "White%", "Black%", "Asian%", "Hisp%",
    # Property details
    "Days", "Mode", "HOA", "Tax", "Year", "Lot",
    # Utilities + images
    "Images", "H2O", "Trash", "Gas", "Elec", "Sewer", "Net",
    # Contact & meta
    "Phone", "Contact", "Name", "Type", "Last", "First", "Desc", "Notes", "Status",
]


# Set derived from list for O(1) membership checking
# Column ORDER comes from the sheet, not from this set
# Exclude Rating and State - these are manual entry only
# Images is now populated from drive_folder_url in DB
MANAGED_COLUMNS = set(DEFAULT_COLUMN_ORDER) - {"Rating", "State"}


# Mapping from scoring weight keys to the score columns they control.
# Only score columns are auto-hidden; raw data columns (White%, etc.) stay visible.
WEIGHT_TO_COLUMNS: dict[str, list[str]] = {
    "dog": ["Dog"],
    "commute": ["Cmte"],
    "quiet": ["Quiet"],
    "value": ["Value"],
    "aesthetics": ["Look"],
    "size": ["Size"],
    "price": ["$Score"],
    "demographics": ["Demo"],
    "schools": ["Schools"],
}


def get_columns_for_user(
    hidden_columns: list[str] | None = None,
    commute_destinations: list[dict] | None = None,
    scoring_weights: dict[str, float] | None = None,
    custom_columns: list[dict] | None = None,
) -> list[str]:
    """Get column list with user-specific columns hidden and dynamic commute columns added.

    Args:
        hidden_columns: List of column names to exclude
        commute_destinations: List of commute destination dicts with 'name' key.
            Destination columns not in DEFAULT_COLUMN_ORDER are inserted before 'Score'.
        scoring_weights: Scoring weight dict. Columns for zero-weight scores are auto-hidden.
        custom_columns: List of {"name": str, "source": str} configs from
            UserConfig.sheet_custom_columns — names appended (in order) at
            the end of the column list, deduped against existing columns.

    Returns:
        Filtered column list in proper order
    """
    if hidden_columns is None:
        hidden_columns = []

    hidden_set = set(hidden_columns)

    # Auto-hide score columns when weight is explicitly set to 0
    if scoring_weights:
        for weight_key, cols in WEIGHT_TO_COLUMNS.items():
            if weight_key in scoring_weights and scoring_weights[weight_key] == 0:
                hidden_set.update(cols)
    columns = [col for col in DEFAULT_COLUMN_ORDER if col not in hidden_set]

    # Add dynamic commute destination columns not already in the list
    if commute_destinations:
        for dest in commute_destinations:
            col_name = dest["name"].title()
            if col_name not in columns and col_name not in hidden_set:
                # Insert after "Score" (in the distance group)
                if "Score" in columns:
                    insert_pos = columns.index("Score") + 1
                else:
                    insert_pos = len(columns)
                columns.insert(insert_pos, col_name)

    # Append user-configured custom columns at the end. These render via
    # row_builder.render_custom_columns from custom_scores; we keep their
    # order stable so the sheet shape matches the YAML / Config tab.
    if custom_columns:
        for cc in custom_columns:
            name = (cc.get("name") or "").strip()
            if name and name not in columns and name not in hidden_set:
                columns.append(name)

    return columns


class SheetsClient:
    """Google Sheets client for rental listings with Dana's column preservation."""

    def __init__(
        self, spreadsheet_id: str, credentials_path: str, sheet_name: str | None = None
    ):
        self.spreadsheet_id = spreadsheet_id
        self.sheet_name = sheet_name  # None = first sheet (default)

        self.service, self.sheet = create_sheets_service(credentials_path)

        # Create sheet if it doesn't exist
        if sheet_name:
            self._ensure_sheet_exists(sheet_name)

        # Create reader/writer components
        self._reader = SheetReader(self.service, self.sheet, spreadsheet_id, sheet_name)
        self._writer = SheetWriter(self.service, self.sheet, spreadsheet_id, sheet_name)

        # Cache for efficiency - load once, update in memory, write once
        self._headers_cache = None
        self._data_cache = None
        self._url_to_row_cache = None

    def _ensure_sheet_exists(self, sheet_name: str) -> None:
        """Create the sheet if it doesn't exist.

        Args:
            sheet_name: Name of the sheet to ensure exists.
        """
        # Check if sheet already exists
        sheet_metadata = self.sheet.get(spreadsheetId=self.spreadsheet_id).execute()
        for sheet_data in sheet_metadata["sheets"]:
            if sheet_data["properties"]["title"] == sheet_name:
                return  # Sheet exists

        # Sheet doesn't exist - create it
        logger.info(f"Creating sheet '{sheet_name}'")
        request = {"addSheet": {"properties": {"title": sheet_name}}}
        self.sheet.batchUpdate(
            spreadsheetId=self.spreadsheet_id, body={"requests": [request]}
        ).execute()

    def _range(self, range_str: str) -> str:
        """Prefix range with sheet name if specified."""
        return self._reader._range(range_str)

    def _get_sheet_id(self) -> int:
        """Get the sheet ID for the current sheet."""
        return self._reader.get_sheet_id()

    def _get_sheet_data(self) -> dict:
        """Get the sheet data (metadata + conditionalFormats etc) for the current sheet."""
        return self._reader.get_sheet_data()

    def _invalidate_cache(self):
        """Clear all caches."""
        self._headers_cache = None
        self._data_cache = None
        self._url_to_row_cache = None

    def read_all(self, use_cache: bool = True) -> list[dict]:
        """Read all rows, returning list of dicts with all columns including Dana's."""
        if use_cache and self._data_cache is not None:
            return self._data_cache

        headers, rows, url_to_row = self._reader.read_all()

        self._headers_cache = headers
        self._data_cache = rows
        self._url_to_row_cache = url_to_row

        return rows

    def get_headers(self, use_cache: bool = True) -> list[str]:
        """Get current headers from sheet."""
        if use_cache and self._headers_cache is not None:
            return self._headers_cache

        self._headers_cache = self._reader.get_headers()
        return self._headers_cache

    def ensure_headers(self):
        """Ensure our managed columns exist as headers.

        For empty sheets: use DEFAULT_COLUMN_ORDER.
        For existing sheets: add any missing managed columns after the last existing managed column.
        """
        current = self.get_headers(use_cache=False)
        if not current:
            # Empty sheet - use default column order + Dana Notes
            headers = DEFAULT_COLUMN_ORDER + ["Dana Notes"]
            self._writer.update_headers(headers)
            self._headers_cache = headers
            return

        # Check for missing managed columns
        current_set = set(current)
        missing = [col for col in DEFAULT_COLUMN_ORDER if col not in current_set]

        if missing:
            # Find position to insert missing columns (after '$' column, which should exist)
            # Insert them in their default order relative to each other
            headers = list(current)
            for col in missing:
                # Find the ideal position based on DEFAULT_COLUMN_ORDER
                default_idx = DEFAULT_COLUMN_ORDER.index(col)
                # Find the column that should come before this one
                insert_pos = len(headers)  # Default to end
                for i, prev_col in enumerate(DEFAULT_COLUMN_ORDER[:default_idx]):
                    if prev_col in headers:
                        insert_pos = headers.index(prev_col) + 1
                # Insert the new column
                headers.insert(insert_pos, col)

            self._writer.update_headers(headers)
            self._headers_cache = headers
            logger.info(f"Added missing columns: {missing}")

    def find_row_by_url(self, url: str) -> int | None:
        """Find row number (1-indexed) for a listing by URL. Returns None if not found."""
        # Ensure cache is populated
        if self._url_to_row_cache is None:
            self.read_all()
        assert self._url_to_row_cache is not None  # Populated by read_all()

        if url in self._url_to_row_cache:
            return self._url_to_row_cache[url] + 2  # +1 for header, +1 for 1-indexing
        return None

    def update_listing(self, url: str, updates: dict[str, str]) -> bool:
        """Update a listing in cache. Call flush_updates() to write to sheet."""
        # Ensure cache is populated
        if self._data_cache is None:
            self.read_all()
        assert self._data_cache is not None  # Populated by read_all()
        assert self._url_to_row_cache is not None  # Populated by read_all()

        if url not in self._url_to_row_cache:
            return False

        row_idx = self._url_to_row_cache[url]
        row_dict = self._data_cache[row_idx]

        # Apply updates only to managed columns
        for col_name, value in updates.items():
            if col_name in MANAGED_COLUMNS:
                row_dict[col_name] = value

        return True

    def add_listing(self, listing: dict[str, str]) -> bool | None:
        """Add a new listing to cache. Call flush_updates() to write to sheet."""
        # Ensure cache is populated
        if self._data_cache is None:
            self.read_all()
        if self._headers_cache is None:
            self.get_headers()
        if self._url_to_row_cache is None:
            self.read_all()
        assert self._data_cache is not None  # Populated by read_all()
        assert self._headers_cache is not None  # Populated by get_headers()
        assert self._url_to_row_cache is not None  # Populated by read_all()

        url = listing.get("URL", "")
        if url and url in self._url_to_row_cache:
            # Already exists - update instead
            return self.update_listing(url, listing)

        # Create new row dict
        row_dict: dict[str, str] = {}
        for header in self._headers_cache:
            if header in MANAGED_COLUMNS:
                row_dict[header] = listing.get(header, "")
            else:
                row_dict[header] = ""  # Dana's columns start empty

        self._data_cache.append(row_dict)
        if url:
            self._url_to_row_cache[url] = len(self._data_cache) - 1
        return None

    def flush_updates(self):
        """Write all cached changes to the sheet in a single batch operation.

        Always sorts by score before writing so sheet stays sorted.
        """
        if self._data_cache is None or self._headers_cache is None:
            return

        # Always sort before flushing so sheet stays sorted
        self.sort_for_views()

        logger.info(f"Flushing {len(self._data_cache)} rows to sheet")

        # Convert cache to rows
        rows = []
        for row_dict in self._data_cache:
            row = [row_dict.get(h, "") for h in self._headers_cache]
            rows.append(row)

        self._writer.write_all(self._headers_cache, rows)

    def update_from_rows(
        self, rows: list[dict[str, Any]], columns: list[str]
    ) -> dict[str, int]:
        """Update sheet from pre-built row dicts.

        Args:
            rows: List of dicts mapping column names to values
            columns: List of column names in display order

        Returns:
            Dict with 'updated' count
        """
        # Ensure we have headers matching the columns
        self._ensure_headers_match(columns)

        # Build values array matching column order
        values = []
        for row in rows:
            row_values = [str(row.get(col, "")) for col in columns]
            values.append(row_values)

        # Clear existing data and write new
        if values:
            self._writer.clear_data()
            count = self._writer.write_data_rows(columns, values)
        else:
            count = 0

        # Populate cache with the data we just wrote (preserving formulas)
        # This avoids a re-read that would lose formula text
        self._headers_cache = columns
        self._data_cache = rows  # Keep original dicts with formula strings
        self._url_to_row_cache = {}
        for i, row in enumerate(rows):
            if row.get("URL"):
                self._url_to_row_cache[row["URL"]] = i

        return {"updated": count}

    def _ensure_headers_match(self, columns: list[str]):
        """Ensure headers match the given column list exactly.

        Unlike ensure_headers(), this replaces headers to match exactly.
        """
        self._writer.update_headers(columns)
        self._headers_cache = columns

    def get_listings_by_status(self, status: str) -> list[dict]:
        """Get all listings with a given status."""
        return [r for r in self.read_all() if r.get("Status") == status]

    def mark_stale(self, url: str, weeks_missing: int):
        """Mark listing as possibly stale or unavailable based on weeks missing."""
        if weeks_missing >= 2:
            self.update_listing(url, {"Status": "UNAVAILABLE"})
        elif weeks_missing >= 1:
            self.update_listing(url, {"Status": "POSSIBLY STALE"})

    def sort_sheet(self):
        """Sort cached data: active listings by score desc, then stale, then unavailable.

        Deprecated: Use sort_for_views() instead.
        """
        return self.sort_for_views()

    def sort_for_views(self):
        """
        Sort sheet by score (descending), with inactive listings at the bottom.

        Sort order:
        1. Active listings (AVAILABLE, FEATURED, date-based) sorted by Score desc
        2. POSSIBLY STALE listings sorted by Score desc
        3. UNAVAILABLE listings sorted by Score desc
        """
        if self._data_cache is None:
            self.read_all()
        assert self._data_cache is not None  # Populated by read_all()

        def _is_date_status(status: str) -> bool:
            """Check if status is date-based like 'Jan 20'."""
            return bool(
                re.match(
                    r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}$",
                    status,
                )
            )

        def sort_key(row):
            status = row.get("Status", "")

            # Determine priority (lower = higher in sheet)
            # All active statuses get priority 0 so they sort purely by score
            if _is_date_status(status) or status in ("FEATURED", "AVAILABLE", ""):
                priority = 0  # Active listings - sort by score
            elif status == "POSSIBLY STALE":
                priority = 1
            elif status == "UNAVAILABLE":
                priority = 2
            else:
                priority = 0  # Unknown statuses treated as active

            try:
                # Support both old and new column names
                score = -float(
                    row.get("Score", row.get("Overall Score", 0)) or 0
                )  # Negative for desc
            except (ValueError, TypeError):
                score = 0
            return (priority, score)

        self._data_cache.sort(key=sort_key)

        # Rebuild URL index after sort
        self._url_to_row_cache = {}
        for i, row in enumerate(self._data_cache):
            if row.get("URL"):
                self._url_to_row_cache[row["URL"]] = i

        logger.info(
            f"Sorted {len(self._data_cache)} rows by score (STALE/UNAVAILABLE at bottom)"
        )

    def apply_conditional_formatting(self, commute_columns: list[str] | None = None):
        """Apply conditional formatting to columns.

        - Numeric columns: Green = best, Yellow = median, Red = worst
        - Status column: Color-coded by status type

        Args:
            commute_columns: Dynamic commute destination column names for gradient formatting
        """
        headers = self.get_headers(use_cache=False)
        row_count = len(self.read_all())
        sheet_id = self._get_sheet_id()

        _apply_conditional_formatting(
            self.service, self.spreadsheet_id, sheet_id, headers, row_count,
            commute_columns=commute_columns,
        )

    def apply_column_formatting(self):
        """Apply column widths and text clipping.

        - Auto-fits most columns based on content
        - Sets fixed widths for URL/Images (narrow, just clickable)
        - Sets fixed widths for Desc/Notes (wide)
        - ALL columns use CLIP to keep rows short
        """
        headers = self.get_headers()
        if not headers:
            return

        sheet_id = self._get_sheet_id()
        row_count = len(self.read_all())

        _apply_column_formatting(
            self.service, self.spreadsheet_id, sheet_id, headers, row_count
        )

    def apply_dropdowns(self):
        """Apply dropdown validation for Rating and State columns."""
        headers = self.get_headers()
        if not headers:
            return

        sheet_id = self._get_sheet_id()
        row_count = len(self.read_all())

        _apply_dropdowns(
            self.service, self.spreadsheet_id, sheet_id, headers, row_count
        )
