#!/usr/bin/env python3
"""Populate the Images column in the sheet with Google Drive folder URLs.

This script:
1. Reads listings from the sheet
2. For each listing, tries multiple folder naming conventions:
   a. listing_id from database (e.g., 'zillow_12345')
   b. listing_{md5[:12]} from URL (legacy naming)
   c. cl_{posting_id} for Craigslist URLs
3. Checks if a local image folder exists OR if the folder exists in Drive
4. Updates the Images column with the Drive folder URL

Usage:
    python scripts/populate_image_urls.py --dry-run  # Preview changes
    python scripts/populate_image_urls.py            # Apply changes
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import argparse
import hashlib
import logging
import re

from googleapiclient.errors import HttpError

from config import get_config
from src.database import ListingDatabase
from src.drive_client import DriveClient
from src.sheets import SheetsClient
from src.utils.retry import retry_with_backoff

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Local directory where images are stored
IMAGE_DIR = Path("listing_images")

# Google Drive parent folder for Rental Images
# The folders inside should match listing_id names

# Drive API page size for folder queries
DRIVE_PAGE_SIZE = 10

# Supported image file extensions
IMAGE_EXTENSIONS = ('.jpg', '.png', '.gif', '.webp')


def get_possible_folder_names(url: str, listing_id: str | None = None) -> list[str]:
    """Generate all possible folder names for a listing.

    Args:
        url: The listing URL
        listing_id: The listing_id from the database (if available)

    Returns:
        List of possible folder names in order of preference
    """
    names = []

    # 1. listing_id from database (new convention: zillow_*, apt_*)
    if listing_id:
        names.append(listing_id)

    if not url:
        return names

    # 2. Craigslist format: cl_{posting_id}
    if 'craigslist.org' in url:
        match = re.search(r'/(\d{8,})\.html', url)
        if match:
            names.append(f'cl_{match.group(1)}')

    # 3. MD5 hash format: listing_{md5[:12]} (legacy from _get_listing_folder_name)
    url_hash = hashlib.md5(url.encode()).hexdigest()[:12]
    names.append(f'listing_{url_hash}')

    return names


@retry_with_backoff(
    max_retries=3,
    initial_delay=1.0,
    backoff_factor=2.0,
    exceptions=(HttpError,),
)
def find_drive_folder_url(drive: DriveClient, folder_name: str) -> str | None:
    """Find a Drive folder by name within the parent folder and return its web URL.

    Args:
        drive: DriveClient instance
        folder_name: Name of the folder to find (e.g., 'zillow_140153534')

    Returns:
        Google Drive web URL for the folder, or None if not found
    """
    # Search within the parent folder
    parent_id = drive.parent_folder_id
    query = (
        f"'{parent_id}' in parents and "
        f"name='{folder_name}' and "
        f"mimeType='application/vnd.google-apps.folder' and "
        f"trashed=false"
    )

    results = drive.service.files().list(
        q=query,
        fields='files(id, name, webViewLink)',
        pageSize=DRIVE_PAGE_SIZE
    ).execute()

    files = results.get('files', [])
    if files:
        return files[0].get('webViewLink')
    return None


@retry_with_backoff(
    max_retries=3,
    initial_delay=1.0,
    backoff_factor=2.0,
    exceptions=(HttpError,),
)
def search_drive_folder_globally(drive: DriveClient, folder_name: str) -> str | None:
    """Search for a folder anywhere in Drive (fallback if not in parent).

    Args:
        drive: DriveClient instance
        folder_name: Name of the folder to find

    Returns:
        Google Drive web URL for the folder, or None if not found
    """
    query = (
        f"name='{folder_name}' and "
        f"mimeType='application/vnd.google-apps.folder' and "
        f"trashed=false"
    )

    results = drive.service.files().list(
        q=query,
        fields='files(id, name, webViewLink)',
        pageSize=DRIVE_PAGE_SIZE
    ).execute()

    files = results.get('files', [])
    if files:
        return files[0].get('webViewLink')
    return None


def _init_stats(total_rows: int) -> dict:
    """Initialize statistics tracking dictionary."""
    return {
        'total': total_rows,
        'already_has_images': 0,
        'no_url': 0,
        'not_in_db': 0,
        'no_local_folder': 0,
        'local_folder_empty': 0,
        'not_in_drive': 0,
        'updated': 0,
        'would_update': 0,
    }


def _find_local_folder_with_images(possible_names: list[str]) -> tuple[str | None, list, bool]:
    """Search local filesystem for a folder with images.

    Args:
        possible_names: List of possible folder names to check

    Returns:
        Tuple of (found_folder_name, local_images_list, found_empty_folder)
    """
    found_empty_local_folder = False

    for folder_name in possible_names:
        local_folder = IMAGE_DIR / folder_name
        if local_folder.exists():
            images = []
            for ext in IMAGE_EXTENSIONS:
                images.extend(local_folder.glob(f'*{ext}'))
            if images:
                return folder_name, images, False
            else:
                found_empty_local_folder = True

    return None, [], found_empty_local_folder


def _find_drive_folder(drive: DriveClient, possible_names: list[str]) -> tuple[str | None, str | None]:
    """Search Drive for a folder matching any of the possible names.

    Args:
        drive: DriveClient instance
        possible_names: List of possible folder names to check

    Returns:
        Tuple of (found_folder_name, drive_url)
    """
    for folder_name in possible_names:
        drive_url = find_drive_folder_url(drive, folder_name)
        if drive_url:
            return folder_name, drive_url
        drive_url = search_drive_folder_globally(drive, folder_name)
        if drive_url:
            return folder_name, drive_url

    return None, None


def _process_row(
    row: dict,
    db: ListingDatabase,
    drive: DriveClient,
    force: bool,
) -> tuple[str | None, dict | None]:
    """Process a single row to find its image folder.

    Args:
        row: Row data from sheet
        db: Database client
        drive: Drive client
        force: Whether to update rows that already have images

    Returns:
        Tuple of (skip_reason, update_data)
        - skip_reason is one of: 'no_url', 'already_has_images', 'not_in_db',
          'no_local_folder', 'local_folder_empty', 'not_in_drive'
        - update_data is dict with url, folder_name, drive_url, num_images
    """
    url = row.get('URL', '')
    current_images = row.get('Images', '')

    if not url:
        return 'no_url', None

    if current_images and not force:
        return 'already_has_images', None

    listing = db.get_listing_by_url(url)
    listing_id = listing.get('listing_id') if listing else None
    possible_names = get_possible_folder_names(url, listing_id)

    if not possible_names:
        return 'not_in_db', None

    # Try local filesystem first
    found_folder_name, local_images, found_empty = _find_local_folder_with_images(possible_names)

    # If no local folder with images, try Drive directly
    if not found_folder_name:
        found_folder_name, drive_url = _find_drive_folder(drive, possible_names)
        if not found_folder_name:
            return 'local_folder_empty' if found_empty else 'no_local_folder', None
    else:
        drive_url = None

    # If we found local images but no drive URL yet, search Drive
    if local_images and not drive_url:
        drive_url = find_drive_folder_url(drive, found_folder_name)
        if not drive_url:
            drive_url = search_drive_folder_globally(drive, found_folder_name)

    if not drive_url:
        logger.debug(f"Not in Drive: {found_folder_name} (local has {len(local_images)} images)")
        return 'not_in_drive', None

    return None, {
        'url': url,
        'folder_name': found_folder_name,
        'drive_url': drive_url,
        'num_images': len(local_images) if local_images else 0,
    }


def _apply_updates(
    sheets: SheetsClient,
    updates: list[dict],
    dry_run: bool,
    stats: dict,
) -> None:
    """Apply updates to the sheet or log dry-run results.

    Args:
        sheets: SheetsClient instance
        updates: List of update data dicts
        dry_run: Whether this is a dry run
        stats: Statistics dict to update
    """
    for update in updates:
        if dry_run:
            stats['would_update'] += 1
            logger.info(f"Would update: {update['folder_name']} -> {update['drive_url']}")
        else:
            sheets.update_listing(update['url'], {'Images': update['drive_url']})
            stats['updated'] += 1
            if stats['updated'] % 10 == 0:
                logger.info(f"Updated {stats['updated']} rows...")

    if not dry_run and updates:
        sheets.flush_updates()
        logger.info(f"Flushed {len(updates)} updates to sheet")


def _log_summary(stats: dict, dry_run: bool) -> None:
    """Log the summary statistics."""
    logger.info("")
    logger.info("=" * 60)
    logger.info("SUMMARY")
    logger.info("=" * 60)
    logger.info(f"Total rows in sheet:        {stats['total']}")
    logger.info(f"Already have Images:        {stats['already_has_images']}")
    logger.info(f"No URL:                     {stats['no_url']}")
    logger.info(f"Not found in database:      {stats['not_in_db']}")
    logger.info(f"No local/Drive folder:      {stats['no_local_folder']}")
    logger.info(f"Local folder empty:         {stats['local_folder_empty']}")
    logger.info(f"Not found in Drive:         {stats['not_in_drive']}")
    logger.info("-" * 60)
    if dry_run:
        logger.info(f"Would update:               {stats['would_update']}")
        logger.info("Run without --dry-run to apply changes.")
    else:
        logger.info(f"Updated:                    {stats['updated']}")


def main():
    parser = argparse.ArgumentParser(
        description='Populate Images column with Google Drive folder URLs'
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Preview changes without updating the sheet'
    )
    parser.add_argument(
        '--force',
        action='store_true',
        help='Update rows even if they already have an Images value'
    )
    args = parser.parse_args()

    config = get_config()
    sheets = SheetsClient(config.sheet_id, config.google_credentials_path)
    drive = DriveClient(config.drive_folder_id, config.google_credentials_path)
    db = ListingDatabase()

    try:
        logger.info(f"Drive parent folder: {config.drive_folder_id}")
        logger.info(f"Local image dir: {IMAGE_DIR.absolute()}")

        rows = sheets.read_all(use_cache=False)
        logger.info(f"Found {len(rows)} rows in sheet")

        stats = _init_stats(len(rows))
        updates = []

        for row in rows:
            skip_reason, update_data = _process_row(row, db, drive, args.force)
            if skip_reason:
                stats[skip_reason] += 1
            elif update_data:
                updates.append(update_data)

        _apply_updates(sheets, updates, args.dry_run, stats)
        _log_summary(stats, args.dry_run)
    finally:
        db.close()


if __name__ == '__main__':
    main()
