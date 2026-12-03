"""
Apify scraper for Zillow rentals.

This module re-exports from the zillow subpackage for backwards compatibility.
New code should import directly from src.scrapers.zillow.

Usage:
    1. Set APIFY_TOKEN environment variable or pass to functions
    2. Run: python apify_scraper.py

Free tier: $5/month credits (~2000-5000 listings)
"""

import json
from pathlib import Path

from dotenv import load_dotenv

# Re-export from zillow subpackage
from src.scrapers.zillow.client import get_client
from src.scrapers.zillow.details import scrape_zillow_details
from src.scrapers.zillow.dana_search import scrape_dana_rentals
from src.scrapers.zillow.search import (
    build_zillow_search_url,
    scrape_zillow_by_zip,
    scrape_zillow_multi_zip,
)

# For backwards compatibility, also expose these at module level
__all__ = [
    "get_client",
    "scrape_zillow_by_zip",
    "scrape_zillow_multi_zip",
    "scrape_zillow_details",
    "scrape_dana_rentals",
    "build_zillow_search_url",
    "save_results",
    "scrape_zillow_rentals",
]

# Load environment variables
load_dotenv()


def save_results(items: list, filename: str) -> Path:
    """Save results to JSON file."""
    output_dir = Path("data/apify_raw")
    output_dir.mkdir(parents=True, exist_ok=True)

    filepath = output_dir / filename
    with open(filepath, "w") as f:
        json.dump(items, f, indent=2)

    print(f"Saved {len(items)} listings to {filepath}")
    return filepath


def scrape_zillow_rentals(
    location: str,
    token=None,
    max_results: int = 500,
) -> list:
    """
    Scrape Zillow rental listings for a location (legacy function).

    Args:
        location: City and state, e.g. "Oakdale, CA"
        token: Apify API token (or set APIFY_TOKEN env var)
        max_results: Maximum listings to return

    Returns:
        List of listing dicts with address, price, beds, baths, etc.
    """
    client = get_client(token)

    search_url = build_zillow_search_url(location, for_rent=True)
    print(f"Scraping Zillow rentals: {search_url[:80]}...")

    run_input = {
        "searchUrls": [{"url": search_url}],
        "maxItems": max_results,
    }

    run = client.actor("maxcopell/zillow-scraper").call(run_input=run_input)
    if run is None:
        raise RuntimeError("Apify actor call returned None")
    items = client.dataset(run["defaultDatasetId"]).list_items().items

    print(f"Found {len(items)} Zillow listings")
    return items


def main():
    """CLI for Apify rental scrapers."""
    import argparse

    parser = argparse.ArgumentParser(description="Scrape rental listings via Apify")
    parser.add_argument(
        "--zips",
        nargs="+",
        help="Zip codes to search (default: San Diego area)",
    )
    parser.add_argument(
        "--price-min",
        type=int,
        default=800,
        help="Min monthly rent (default: 800)",
    )
    parser.add_argument(
        "--price-max",
        type=int,
        default=2500,
        help="Max monthly rent (default: 2500)",
    )
    parser.add_argument(
        "--no-details",
        action="store_true",
        help="Skip fetching full details (faster, cheaper)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Estimate costs without making API calls",
    )
    parser.add_argument(
        "--cache-stats",
        action="store_true",
        help="Show cache statistics and exit",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Parallel workers (default: 4)",
    )
    args = parser.parse_args()

    # Show cache stats if requested
    if args.cache_stats:
        from src.cache.apify_cache import ApifyCache

        cache = ApifyCache()
        stats = cache.get_stats()
        print("=== Apify Cache Stats ===")
        for key, value in stats.items():
            print(f"  {key}: {value}")
        return

    # Run the scraper
    results = scrape_dana_rentals(
        zip_codes=args.zips,
        price_min=args.price_min,
        price_max=args.price_max,
        fetch_details=not args.no_details,
        dry_run=args.dry_run,
        max_workers=args.workers,
    )

    return results


if __name__ == "__main__":
    main()
