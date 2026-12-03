"""Rebuild sheet functionality.

This package provides functionality to rebuild Google Sheets from database state.
It is split into three modules by responsibility:

- row_fetcher: Functions for filtering listings and building row data
- image_linker: Functions for linking Drive image folders to sheet cells
- rebuilder: Main orchestration and sheet writing functions
- formatting/: Subpackage for conditional formatting, column widths, dropdowns

Imports are lazy to avoid circular dependencies with sheet_formatting.py.
Use explicit imports like:
    from src.sheet.rebuilder import rebuild_sheet_from_db
    from src.sheet.formatting import apply_conditional_formatting

Available exports (via lazy import):
    rebuild_sheet_from_db, rebuild_all_user_sheets, rebuild_user_sheet,
    _should_include_listing, _build_rows_for_sheet,
    _get_drive_image_folders, _get_sheet_image_column_info,
    _build_image_link_updates, _update_image_links_for_sheet, _col_letter,
    _rebuild_to_named_sheet, _ensure_sheet_exists, _write_sheet_data,
    _apply_all_formatting
"""

from typing import Any


def __getattr__(name: str) -> Any:
    """Lazy import to avoid circular dependencies."""
    if name in (
        "rebuild_sheet_from_db",
        "rebuild_all_user_sheets",
        "rebuild_user_sheet",
        "_rebuild_to_named_sheet",
        "_ensure_sheet_exists",
        "_write_sheet_data",
        "_apply_all_formatting",
    ):
        from .rebuilder import (
            _apply_all_formatting,
            _ensure_sheet_exists,
            _rebuild_to_named_sheet,
            _write_sheet_data,
            rebuild_all_user_sheets,
            rebuild_sheet_from_db,
            rebuild_user_sheet,
        )

        return locals()[name]
    elif name in ("_should_include_listing", "_build_rows_for_sheet"):
        from .row_fetcher import _build_rows_for_sheet, _should_include_listing

        return locals()[name]
    elif name in (
        "_get_drive_image_folders",
        "_get_sheet_image_column_info",
        "_build_image_link_updates",
        "_update_image_links_for_sheet",
        "_col_letter",
    ):
        from .image_linker import (
            _build_image_link_updates,
            _col_letter,
            _get_drive_image_folders,
            _get_sheet_image_column_info,
            _update_image_links_for_sheet,
        )

        return locals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
