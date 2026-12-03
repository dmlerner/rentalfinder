# src/pipeline/image_phase.py
"""Image download phase: download listing images locally for Insync to sync to Drive."""

import logging
from pathlib import Path
from typing import Any

# Re-export public API from subpackage
from .images import (
    _build_download_queue,
    _download_image,
    _download_images_for_listing,
    _parse_image_urls,
    _sanitize_folder_name,
    download_listing_images,
    update_db_drive_links,
    update_sheet_image_links,
    wait_for_drive_sync,
)

logger = logging.getLogger(__name__)


def run_image_phase(
    listings: list[dict[str, Any]],
    images_dir: Path,
    spreadsheet_id: str,
    credentials_path: str,
    wait_for_sync: bool = True,
    sync_timeout: int = 300,
) -> dict[str, Any]:
    """
    Run complete image phase: download images locally, wait for Insync sync, update sheet.

    Args:
        listings: List of listing dicts
        images_dir: Local images directory (Insync syncs to Drive)
        spreadsheet_id: Google Sheets ID
        credentials_path: Service account credentials path
        wait_for_sync: Whether to wait for Insync Drive sync
        sync_timeout: Max seconds to wait for sync

    Returns:
        Combined stats dict
    """
    stats = {"download": {}, "sync": False, "sheet_update": {}}

    stats["download"] = download_listing_images(listings, images_dir)

    if not wait_for_sync:
        logger.info("Skipping sync wait - run sync_images_to_db.py later")
        return stats

    local_count = len([p for p in images_dir.iterdir() if p.is_dir()])

    stats["sync"] = wait_for_drive_sync(
        credentials_path, local_count, timeout_seconds=sync_timeout
    )

    if stats["sync"]:
        stats["sheet_update"] = update_sheet_image_links(
            spreadsheet_id, credentials_path
        )

    return stats


__all__ = [
    "run_image_phase",
    "download_listing_images",
    "wait_for_drive_sync",
    "update_sheet_image_links",
    "update_db_drive_links",
    "_sanitize_folder_name",
    "_download_image",
    "_parse_image_urls",
    "_build_download_queue",
    "_download_images_for_listing",
]
