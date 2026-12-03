#!/usr/bin/env python3
"""Backfill Desc column with descriptions from the database."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.database import ListingDatabase
from src.sheets import SheetsClient

SHEET_ID = 'YOUR_SHEET_ID'
CREDS_PATH = 'google_sheets_credentials.json'

def backfill():
    # Get absolute path to creds
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    creds_path = os.path.join(project_root, CREDS_PATH)
    db_path = os.path.join(project_root, 'listings.db')

    client = SheetsClient(SHEET_ID, creds_path)
    db = ListingDatabase(db_path)

    rows = client.read_all(use_cache=False)
    print(f"Checking {len(rows)} rows...")

    updates = 0
    for row in rows:
        url = row.get('URL', '')
        current_desc = row.get('Desc', '')

        if current_desc:  # Already has description
            continue

        # Look up in database
        listing = db.get_listing_by_url(url)
        if listing and listing.get('description'):
            client.update_listing(url, {'Desc': listing['description']})
            updates += 1
            if updates <= 3:
                print(f"  Updated: {url[:60]}...")

    if updates > 0:
        print(f"\nFlushing {updates} updates...")
        client.flush_updates()
        print(f"Done! Updated {updates} descriptions.")
    else:
        print("No updates needed.")

    db.close()

if __name__ == '__main__':
    backfill()
