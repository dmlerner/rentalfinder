#!/usr/bin/env python3
"""One-time migration: rename sheet columns from old names to new short names."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.sheets import MANAGED_COLUMNS, SheetsClient

SHEET_ID = 'YOUR_SHEET_ID'
CREDS_PATH = 'google_sheets_credentials.json'

# Old name -> New name mapping
COLUMN_RENAMES = {
    'Price': '$',
    'Beds': 'Bed',
    'Baths': 'Bath',
    'Dog Score': 'Dog',
    'Aesthetics': 'Look',
    'Quiet Score': 'Quiet',
    'Commute Work': 'Work',
    'Commute Oakdale': 'Oakdale',
    'Commute Pine hills': 'Alex',
    'Overall Score': 'Score',
    'Days Listed': 'Days',
    'Images Link': 'Images',
    'Last Seen': 'Last',
    'First Seen': 'First',
    'Dog Notes': 'Notes',
}

def migrate():
    client = SheetsClient(SHEET_ID, CREDS_PATH)

    # Get current headers
    current_headers = client.get_headers(use_cache=False)
    print(f"Current headers: {current_headers}")

    # Build new headers list - use MANAGED_COLUMNS order + Dana Notes
    # First, show what's being renamed
    for h in current_headers:
        if h in COLUMN_RENAMES:
            print(f"  Renaming: {h} -> {COLUMN_RENAMES[h]}")

    # New columns to add (those in MANAGED_COLUMNS not in current headers after rename)
    current_renamed = set()
    for h in current_headers:
        if h in COLUMN_RENAMES:
            current_renamed.add(COLUMN_RENAMES[h])
        else:
            current_renamed.add(h)

    for col in MANAGED_COLUMNS:
        if col not in current_renamed:
            print(f"  Adding new column: {col}")

    # Build final headers: MANAGED_COLUMNS + Dana Notes
    new_headers = list(MANAGED_COLUMNS)
    if 'Dana Notes' in current_headers:
        new_headers.append('Dana Notes')

    print(f"\nNew headers: {new_headers}")

    if '--dry-run' in sys.argv:
        print("\n[DRY RUN] No changes made.")
        return

    # Read all data
    rows = client.read_all(use_cache=False)

    # Rebuild data with new headers
    new_data = [new_headers]
    for row in rows:
        new_row = []
        for h in new_headers:
            # Try new name first, then old name
            old_name = next((k for k, v in COLUMN_RENAMES.items() if v == h), h)
            value = row.get(h, row.get(old_name, ''))
            new_row.append(value)
        new_data.append(new_row)

    # Write back to sheet
    client.sheet.values().update(
        spreadsheetId=client.spreadsheet_id,
        range='A1',
        valueInputOption='USER_ENTERED',
        body={'values': new_data}
    ).execute()

    print(f"\nMigration complete! Updated {len(rows)} rows.")

if __name__ == '__main__':
    migrate()
