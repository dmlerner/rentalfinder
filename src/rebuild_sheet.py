#!/usr/bin/env python3
"""Rebuild a sheet from database state with full formatting.

This module is a thin wrapper that re-exports from the src.sheet package
for backwards compatibility. All functionality has been split into:

- src/sheet/row_fetcher.py - Listing filtering and row building
- src/sheet/image_linker.py - Drive image folder linking
- src/sheet/rebuilder.py - Main orchestration and sheet writing
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import logging

# Re-export everything from the sheet package for backwards compatibility
from src.sheet import (
    rebuild_all_user_sheets,
    rebuild_sheet_from_db,
)

logger = logging.getLogger(__name__)

if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO)

    parser = argparse.ArgumentParser(description="Rebuild sheet from database")
    parser.add_argument(
        "--sheet", type=str, help="Name for new sheet (default: update main)"
    )
    parser.add_argument("--no-formatting", action="store_true", help="Skip formatting")
    parser.add_argument("--no-images", action="store_true", help="Skip image links")
    parser.add_argument("--user", type=str, required=True, help="User ID (e.g. dana, kim, alex)")
    parser.add_argument(
        "--all-users",
        action="store_true",
        help="Rebuild sheets for all users in sheet_mappings.json",
    )
    args = parser.parse_args()

    if args.all_users:
        # Rebuild all user sheets from sheet_mappings.json
        all_stats = rebuild_all_user_sheets(
            apply_formatting=not args.no_formatting,
        )
        print("\nRebuild complete for all users:")
        for user_id, stats in all_stats.items():
            if "error" in stats:
                print(f"  {user_id}: ERROR - {stats['error']}")
            else:
                print(f"  {user_id}: {stats['rows_written']} rows")
    else:
        stats = rebuild_sheet_from_db(
            sheet_name=args.sheet,
            apply_formatting=not args.no_formatting,
            apply_image_links=not args.no_images,
            user_id=args.user,
        )
        print(f"Rebuild complete: {stats}")
