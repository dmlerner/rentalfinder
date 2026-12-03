#!/usr/bin/env python3
"""Rescore all listings with new 1-100 scale using streaming pipeline.

This script:
1. Clears claude_analyzed flag from all listings (to force re-analysis)
2. Streams Claude analysis and updates sheet as each listing completes
3. Refreshes user config every 5 minutes to pick up prompt changes
4. Applies formatting at the end

Usage:
    python scripts/rescore_1_100.py              # Run full rescore
    python scripts/rescore_1_100.py --dry-run    # Show what would be done
    python scripts/rescore_1_100.py --workers 10 # Use 10 parallel workers
"""

import argparse
import logging
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import get_config
from src.claude_invoker import ClaudeInvoker
from src.config_sheet import get_claude_prompts, get_config_tab_name, read_config_from_sheet
from src.database import ListingDatabase
from src.models.listing import Listing
from src.pipeline.claude_analysis_phase import run_claude_analysis_stream
from src.pipeline.output.link_formatters import format_maps_link
from src.pipeline.output.listing_builder import build_listing_row
from src.sheets import SheetsClient
from src.user_config import load_user_config

logger = logging.getLogger(__name__)

TARGET_CITIES = ['Oakdale', 'Riverton', 'Fairview', 'Springfield', 'Lakewood']
MAX_BUDGET = 2000
CONFIG_REFRESH_INTERVAL = 300  # Refresh config every 5 minutes


def load_claude_prompts(config, user_id: str = "dana") -> dict[str, str]:
    """Load Claude prompts from user's Config sheet tab."""
    try:
        user_config = load_user_config(user_id)
        config_tab = get_config_tab_name(user_id)
        sheet_config = read_config_from_sheet(
            user_config.sheet_id,
            config.google_credentials_path,
            config_tab,
        )
        prompts = get_claude_prompts(sheet_config)
        logger.info(f"Loaded custom prompts from {config_tab} sheet")
        if prompts.get("dog_prompt"):
            logger.info(f"  Dog prompt: {prompts['dog_prompt'][:80]}...")
        return prompts
    except Exception as e:
        logger.warning(f"Could not load custom prompts from {get_config_tab_name(user_id)}: {e}")
        return {}


def rescore_listings(
    dry_run: bool = False,
    max_workers: int = 5,
):
    """Rescore all listings with new 1-100 scale, streaming to sheet."""
    config = get_config()
    db = ListingDatabase()

    # Get all listings in target cities
    all_listings = db.get_listings()
    target_listings = [
        l for l in all_listings
        if l.get('city') in TARGET_CITIES
    ]

    logger.info(f"Total listings: {len(all_listings)}")
    logger.info(f"Target city listings: {len(target_listings)}")

    # Count how many have images
    with_images = sum(1 for l in target_listings if l.get('image_urls'))
    logger.info(f"Listings with images: {with_images}")

    if dry_run:
        logger.info("\nDRY RUN - would process:")
        logger.info(f"  Clear claude_analyzed flag on {len(target_listings)} listings")
        logger.info(f"  Stream Claude analysis with {max_workers} workers")
        logger.info(f"  Update sheet as each listing completes")
        return

    # Step 1: Clear claude_analyzed flag for ALL listings with old 1-5 scores
    logger.info("\n=== Step 1: Clearing claude_analyzed flags for old 1-5 scores ===")
    cleared = 0
    for listing in target_listings:
        dog = listing.get('dog_score')
        aesthetics = listing.get('aesthetics')
        # Clear flag if has old 1-5 scale scores OR if flag was set
        has_old_scores = (dog is not None and dog <= 5) or (aesthetics is not None and aesthetics <= 5)
        if has_old_scores or listing.get('claude_analyzed'):
            listing['claude_analyzed'] = False
            # Also clear old scores so they get recalculated
            listing['dog_score'] = None
            listing['aesthetics'] = None
            db.insert_listing(listing)
            cleared += 1
    logger.info(f"Cleared flag and scores on {cleared} listings")

    # Step 2: Set up sheet client
    logger.info("\n=== Step 2: Setting up Google Sheet ===")
    sheets = SheetsClient(config.sheet_id, config.google_credentials_path)
    sheets.ensure_headers()

    existing_rows = sheets.read_all()
    existing_urls = {r.get("URL", "") for r in existing_rows}
    url_to_status = {r.get("URL", ""): r.get("Status", "") for r in existing_rows}
    today = date.today().isoformat()

    logger.info(f"Existing rows in sheet: {len(existing_rows)}")

    # Step 3: Stream Claude analysis and update sheet
    logger.info(f"\n=== Step 3: Streaming Claude analysis ({max_workers} workers) ===")

    # Load custom prompts from Config sheet
    custom_prompts = load_claude_prompts(config)
    invoker = ClaudeInvoker(timeout_seconds=300, custom_prompts=custom_prompts)
    last_config_refresh = time.time()

    # Re-fetch listings after clearing flags
    target_listings = [
        l for l in db.get_listings()
        if l.get('city') in TARGET_CITIES
    ]

    # Create generator from list
    def listing_generator():
        for l in target_listings:
            yield l

    # Stats
    analyzed = 0
    updated = 0
    added = 0
    skipped = 0
    flush_interval = 10  # Flush to sheet every N listings

    # Stream analysis
    analysis_stream = run_claude_analysis_stream(
        listing_stream=listing_generator(),
        claude_invoker=invoker,
        db=db,
        max_workers=max_workers,
    )

    for listing_dict in analysis_stream:
        analyzed += 1

        # Refresh config periodically to pick up prompt changes
        if time.time() - last_config_refresh > CONFIG_REFRESH_INTERVAL:
            logger.info("Refreshing config from sheet...")
            custom_prompts = load_claude_prompts(config)
            invoker.update_prompts(custom_prompts)
            last_config_refresh = time.time()

        # Skip non-eligible listings
        listing = Listing.from_dict(listing_dict)
        if listing.is_55_plus_community():
            skipped += 1
            continue
        if listing.price and listing.price > MAX_BUDGET:
            skipped += 1
            continue
        if listing.listing_type == "unit":
            skipped += 1
            continue

        url = listing.url
        if not url:
            skipped += 1
            continue

        # Build row data with new scores
        row_data = build_listing_row(
            listing,
            None,  # analysis object not needed - scores are in listing_dict
            url_to_status.get(url),
            today,
            False,  # over_budget
            listing.city not in TARGET_CITIES if listing.city else False,
        )

        # Update or add to sheet
        if url in existing_urls:
            sheets.update_listing(url, row_data)
            updated += 1
        else:
            row_data["URL"] = url
            row_data["Address"] = format_maps_link(
                listing.address, listing.city, listing.zip_code
            )
            row_data["First"] = today
            sheets.add_listing(row_data)
            added += 1
            existing_urls.add(url)

        # Log progress and flush periodically (flush_updates auto-sorts)
        total_processed = updated + added
        if total_processed % flush_interval == 0:
            sheets.flush_updates()
            logger.info(
                f"  Progress: {analyzed} analyzed, {updated} updated, {added} added "
                f"(Dog: {listing_dict.get('dog_score')}, Look: {listing_dict.get('aesthetics')})"
            )

    # Final flush (auto-sorts)
    sheets.flush_updates()

    logger.info(f"\n=== Step 4: Applying formatting ===")
    sheets.apply_conditional_formatting()
    sheets.apply_column_formatting()
    sheets.apply_dropdowns()

    logger.info(f"\nComplete!")
    logger.info(f"  Analyzed: {analyzed}")
    logger.info(f"  Updated: {updated}")
    logger.info(f"  Added: {added}")
    logger.info(f"  Skipped: {skipped}")


def main():
    parser = argparse.ArgumentParser(description='Rescore listings with 1-100 scale (streaming)')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be done')
    parser.add_argument('--workers', type=int, default=5, help='Parallel Claude workers')
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )

    rescore_listings(
        dry_run=args.dry_run,
        max_workers=args.workers,
    )


if __name__ == '__main__':
    main()
