#!/usr/bin/env python3
"""Run Claude analysis on listings missing scores, extract utilities for all.

This is a standalone script that can be run to:
1. Re-analyze listings missing dog_score/aesthetics (with images)
2. Extract utilities info from descriptions
3. Update the database and sheet

Usage:
    python run_analysis.py              # Analyze missing + extract utilities
    python run_analysis.py --dry-run    # Show what would be analyzed
    python run_analysis.py --utilities-only  # Only extract utilities, no Claude
    python run_analysis.py --update-sheet    # Also update the Google Sheet
"""

import argparse
import logging
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from config import get_config
from src.claude_invoker import ClaudeInvoker
from src.database import ListingDatabase
from src.models.listing import Listing
from src.pipeline.analysis_phase import (
    analyze_listing_with_claude,
    analyze_listing_with_heuristics,
    extract_utilities,
)
from src.pipeline.output_phase import update_sheet
from src.sheets import SheetsClient

logger = logging.getLogger(__name__)

TARGET_CITIES = ['Oakdale', 'Riverton', 'Fairview', 'Springfield', 'Lakewood']
MAX_BUDGET = 2000


def sanitize_folder_name(address: str, city: str) -> str:
    """Create a valid folder name from address and city."""
    if address and city:
        name = f"{address}, {city}"
    elif address:
        name = address
    elif city:
        name = f"(Undisclosed), {city}"
    else:
        return ""
    return re.sub(r'[<>:"/\\|?*]', '', name)[:100]


def find_listing_images(listing_dict: dict, images_dir: Path) -> list[str]:
    """Find local image files for a listing."""
    folder_name = sanitize_folder_name(
        listing_dict.get('address', ''),
        listing_dict.get('city', '')
    )
    if not folder_name:
        return []

    folder_path = images_dir / folder_name
    if not folder_path.exists():
        return []

    images = list(folder_path.glob('*.jpg')) + list(folder_path.glob('*.png'))
    return [str(p) for p in sorted(images)[:5]]  # Limit to 5 images


def run_analysis(
    dry_run: bool = False,
    utilities_only: bool = False,
    update_sheet_after: bool = False,
    max_workers: int = 3,
    force_reanalyze: bool = False,
):
    """Run analysis on listings needing it."""
    config = get_config()
    db = ListingDatabase()
    images_dir = Path('images')

    all_listings = db.get_listings()
    logger.info(f"Total listings in database: {len(all_listings)}")

    # Find listings needing Claude analysis
    if force_reanalyze:
        # Force reanalyze ALL listings in target cities
        needs_analysis = [
            l for l in all_listings
            if l.get('city') in TARGET_CITIES
        ]
        logger.info("FORCE REANALYZE mode: will re-score all listings")
    else:
        needs_analysis = [
            l for l in all_listings
            if (not l.get('dog_score') or not l.get('aesthetics'))
            and l.get('city') in TARGET_CITIES
        ]

    # Find listings needing utilities extraction
    needs_utilities = [
        l for l in all_listings
        if not l.get('utilities_included')
        and l.get('city') in TARGET_CITIES
    ]

    logger.info(f"Listings needing Claude analysis: {len(needs_analysis)}")
    logger.info(f"Listings needing utilities extraction: {len(needs_utilities)}")

    if dry_run:
        logger.info("\nDRY RUN - would process:")
        logger.info(f"  Claude analysis: {len(needs_analysis)} listings")
        for l in needs_analysis[:5]:
            images = find_listing_images(l, images_dir)
            logger.info(f"    - {l.get('address', 'Unknown')[:35]}, {l.get('city', '')} ({len(images)} images)")
        if len(needs_analysis) > 5:
            logger.info(f"    ... and {len(needs_analysis) - 5} more")

        logger.info(f"  Utilities extraction: {len(needs_utilities)} listings")
        return

    # Extract utilities for all that need it (fast, no API)
    logger.info("\n=== Extracting utilities ===")
    utilities_updated = 0
    for listing_dict in needs_utilities:
        listing = Listing.from_dict(listing_dict)
        utilities = extract_utilities(listing)
        if utilities:
            listing_dict['utilities_included'] = utilities
            db.insert_listing(listing_dict)
            utilities_updated += 1

    logger.info(f"Updated utilities for {utilities_updated} listings")

    if utilities_only:
        logger.info("Utilities-only mode, skipping Claude analysis")
    elif needs_analysis:
        # Run Claude analysis (expensive, with images)
        logger.info(f"\n=== Running Claude analysis on {len(needs_analysis)} listings ===")

        invoker = ClaudeInvoker(timeout_seconds=300)
        lock = threading.Lock()
        completed_count = [0]
        success_count = [0]

        def analyze_one(listing_dict):
            """Analyze a single listing."""
            try:
                listing = Listing.from_dict(listing_dict)
                image_paths = find_listing_images(listing_dict, images_dir)

                if image_paths:
                    analysis, utilities = analyze_listing_with_claude(listing, image_paths, invoker)
                else:
                    analysis = analyze_listing_with_heuristics(listing)
                    utilities = None

                # Update listing dict with analysis results
                listing_dict['dog_score'] = analysis.dog.score
                listing_dict['dog_notes'] = analysis.dog.notes
                listing_dict['aesthetics'] = analysis.aesthetics
                listing_dict['claude_analyzed'] = True

                # Save utilities if returned
                if utilities:
                    listing_dict['util_water'] = utilities.get('water')
                    listing_dict['util_trash'] = utilities.get('trash')
                    listing_dict['util_gas'] = utilities.get('gas')
                    listing_dict['util_electric'] = utilities.get('electric')
                    listing_dict['util_sewer'] = utilities.get('sewer')
                    listing_dict['util_internet'] = utilities.get('internet')

                return listing_dict, None
            except Exception as e:
                return listing_dict, str(e)

        # Run analysis in parallel (but not too parallel - Claude rate limits)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(analyze_one, ld): ld for ld in needs_analysis}

            for future in as_completed(futures):
                listing_dict, error = future.result()

                with lock:
                    completed_count[0] += 1
                    if not error:
                        db.insert_listing(listing_dict)
                        success_count[0] += 1
                        logger.info(
                            f"  [{completed_count[0]}/{len(needs_analysis)}] "
                            f"{listing_dict.get('address', 'Unknown')[:30]} - "
                            f"Dog: {listing_dict.get('dog_score')}, Look: {listing_dict.get('aesthetics')}"
                        )
                    else:
                        logger.warning(
                            f"  [{completed_count[0]}/{len(needs_analysis)}] "
                            f"FAILED: {listing_dict.get('address', 'Unknown')[:30]} - {error}"
                        )

        logger.info(f"\nClaude analysis complete: {success_count[0]}/{len(needs_analysis)} succeeded")

    # Optionally update sheet
    if update_sheet_after:
        logger.info("\n=== Updating Google Sheet ===")
        sheets = SheetsClient(config.sheet_id, config.google_credentials_path)

        # Get all eligible listings
        eligible = []
        for listing_dict in db.get_listings():
            if listing_dict.get('city') not in TARGET_CITIES:
                continue
            listing = Listing.from_dict(listing_dict)
            if listing.is_55_plus_community():
                continue
            eligible.append((listing, None))

        stats = update_sheet(
            sheets_client=sheets,
            listings_with_analysis=eligible,
            target_cities=TARGET_CITIES,
            max_budget=MAX_BUDGET,
        )
        logger.info(f"Sheet update: {stats['new_count']} new, {stats['updated_count']} updated")

    logger.info("\nDone!")


def main():
    parser = argparse.ArgumentParser(description='Run Claude analysis on listings')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be analyzed')
    parser.add_argument('--utilities-only', action='store_true', help='Only extract utilities, skip Claude')
    parser.add_argument('--update-sheet', action='store_true', help='Update Google Sheet after analysis')
    parser.add_argument('--workers', type=int, default=3, help='Number of parallel Claude workers')
    parser.add_argument('--force-reanalyze', action='store_true', help='Re-analyze ALL listings (for 1-100 rescoring)')
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )

    run_analysis(
        dry_run=args.dry_run,
        utilities_only=args.utilities_only,
        update_sheet_after=args.update_sheet,
        max_workers=args.workers,
        force_reanalyze=args.force_reanalyze,
    )


if __name__ == '__main__':
    main()
