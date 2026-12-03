#!/usr/bin/env python3
"""Test scraping for-sale listings from a single zip code.

Budget: ~$0.20 for 100 results

Usage:
    python scripts/test_buy_scrape.py           # Dry run only (no API cost)
    python scripts/test_buy_scrape.py --real    # Actually call API
"""

import sys
sys.path.insert(0, ".")

# Import scraper_phase first to avoid circular import issues
# The zillow module has a circular import that only works if
# certain modules are imported in the right order
import src.pipeline.scraper_phase  # noqa: F401

from src.scrapers.zillow.search import scrape_zillow_by_zip, reset_session_spend, get_session_spend

def main():
    real_run = "--real" in sys.argv

    # Reset spend tracking
    reset_session_spend()

    # Use Oakdale (80001) as test zip code
    zip_code = "80001"

    if not real_run:
        print("=== DRY RUN MODE (add --real to actually call API) ===")
        print(f"Would scrape {zip_code} for-sale listings")
        print(f"Estimated cost: ~$0.10-0.20 for 20 items")
        return

    print("=== REAL SCRAPE ===")
    results = scrape_zillow_by_zip(
        zip_code=zip_code,
        for_rent=False,  # Search for SALE
        max_items=20,
        max_spend=0.50,  # Cap at $0.50
        use_cache=True,
        force_refresh=True,
        priceMin=300000,
        priceMax=700000,
    )

    print(f"\nGot {len(results)} for-sale listings")
    print(f"Total spent: ${get_session_spend():.2f}")

    # Show sample
    if results:
        sample = results[0]
        print(f"\nSample listing:")
        print(f"  Address: {sample.get('address')}")
        print(f"  Price: ${sample.get('price'):,}" if sample.get('price') else "  Price: N/A")
        print(f"  Mode: {sample.get('listing_mode', 'unknown')}")
        print(f"  Year Built: {sample.get('year_built')}")

if __name__ == "__main__":
    main()
