#!/usr/bin/env python3
"""Sync Google Drive folder URLs to sheet after Insync uploads images.

Run this after Insync has synced the listing_images folder to Google Drive.
It finds the Drive folder IDs and updates the sheet with clickable links.
"""

import sys

sys.path.insert(0, '.')

import logging
from pathlib import Path

from config import get_config
from src.database import ListingDatabase
from src.drive_client import DriveClient
from src.sheets import SheetsClient

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

IMAGE_DIR = Path("listing_images")


def find_drive_folder_by_name(drive, folder_name: str) -> str | None:
    """Find a Drive folder by name and return its web URL."""
    # Search for folder by name
    query = f"name='{folder_name}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
    results = drive.service.files().list(
        q=query,
        fields='files(id, name, webViewLink)',
        pageSize=10
    ).execute()

    files = results.get('files', [])
    if files:
        return files[0].get('webViewLink')
    return None


def main():
    config = get_config()
    drive = DriveClient(config.drive_folder_id, config.google_credentials_path)
    sheets = SheetsClient(config.sheet_id, config.google_credentials_path)
    db = ListingDatabase()

    # Get all local listing folders
    local_folders = [f.name for f in IMAGE_DIR.iterdir() if f.is_dir()]
    logger.info(f"Found {len(local_folders)} local image folders")

    # Map listing_id to URL from database
    listings = db.get_listings()
    id_to_url = {}
    for l in listings:
        listing_id = l.get('listing_id', '')
        url = l.get('url', '')
        if listing_id and url:
            # Try exact match and cleaned version
            id_to_url[listing_id] = url
            id_to_url[listing_id.replace('/', '_').replace(' ', '_')] = url

    # Find Drive URLs for each folder
    found = 0
    folder_urls = {}  # listing_url -> drive_folder_url

    for folder_name in local_folders:
        drive_url = find_drive_folder_by_name(drive, folder_name)
        if drive_url:
            # Find the listing URL for this folder
            listing_url = id_to_url.get(folder_name)
            if listing_url:
                folder_urls[listing_url] = drive_url
                found += 1

        if (found + 1) % 20 == 0:
            logger.info(f"Progress: checked {found} folders, found {len(folder_urls)} Drive URLs")

    logger.info(f"Found {len(folder_urls)} Drive folder URLs")

    if not folder_urls:
        logger.warning("No Drive URLs found. Has Insync finished syncing?")
        logger.info("Check: https://drive.google.com and look for listing_images folder")
        return

    # Update sheet
    logger.info("Updating sheet with Drive folder URLs...")
    sheets._invalidate_cache()

    updated = 0
    for listing_url, drive_url in folder_urls.items():
        if sheets.update_listing(listing_url, {'Images Link': drive_url}):
            updated += 1

    sheets.flush_updates()
    logger.info(f"Updated {updated} listings with Drive folder URLs")


if __name__ == '__main__':
    main()
