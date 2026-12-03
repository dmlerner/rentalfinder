"""Legacy rental search convenience function (default zip codes for San Diego area).

Kept for backwards compatibility with standalone CLI. Production pipeline uses
scrape_all_sources() from scraper_phase.py instead.
"""

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from src.scrapers.zillow.search import scrape_zillow_by_zip

# Default zip codes for Dana's search area (Oakdale corridor)
DEFAULT_ZIP_CODES = ["80001", "80002", "80003", "80004", "80005"]

# Zip code to city name mapping
ZIP_NAMES = {
    "80001": "Oakdale",
    "80002": "Riverton",
    "80003": "Fairview",
    "80004": "Springfield",
    "80005": "Lakewood",
}


def scrape_dana_rentals(
    zip_codes: list[str] | None = None,
    price_min: int = 800,
    price_max: int = 2000,
    fetch_details: bool = True,
    dry_run: bool = False,
    max_workers: int = 4,
) -> dict[str, list[dict]]:
    """
    Scrape rentals for Dana's apartment search.

    Runs in parallel, respects cache, filters to budget.

    Args:
        zip_codes: List of zip codes (default: Oakdale corridor)
        price_min: Min monthly rent (default: $800)
        price_max: Max monthly rent (default: $2000)
        fetch_details: Get full listing details (default: True)
        dry_run: Estimate costs without API calls (default: False)
        max_workers: Parallel workers (default: 4)

    Returns:
        Dict mapping zip code to list of listings
    """
    if zip_codes is None:
        zip_codes = DEFAULT_ZIP_CODES

    results = {}

    def scrape_one(zip_code: str):
        name = ZIP_NAMES.get(zip_code, zip_code)
        print(f"\n[START] {name} ({zip_code})")

        listings = scrape_zillow_by_zip(
            zip_code,
            fetch_details=fetch_details,
            dry_run=dry_run,
            priceMin=price_min,
            priceMax=price_max,
        )

        print(f"[DONE] {name}: {len(listings)} rentals")
        return zip_code, listings

    # Run in parallel
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(scrape_one, z): z for z in zip_codes}

        for future in as_completed(futures):
            zip_code, listings = future.result()
            results[zip_code] = listings

    # Print summary
    _print_summary(results, zip_codes, price_min, price_max, dry_run)

    return results


def _print_summary(
    results: dict[str, list[dict]],
    zip_codes: list[str],
    price_min: int,
    price_max: int,
    dry_run: bool,
):
    """Print search summary."""
    print(f"\n{'=' * 50}")
    print("SUMMARY")
    print("=" * 50)

    total = 0
    for zip_code in zip_codes:
        name = ZIP_NAMES.get(zip_code, zip_code)
        count = len(results.get(zip_code, []))
        total += count
        print(f"  {name} ({zip_code}): {count} rentals")

    print(f"\nTotal: {total} rentals in budget ${price_min}-${price_max}")

    # Save combined results
    if not dry_run and total > 0:
        save_results(results)


def save_results(results: dict[str, list[dict]]) -> Path:
    """Save combined results to JSON file."""
    all_listings = []
    for listings in results.values():
        all_listings.extend(listings)

    output_dir = Path("data/apify_raw")
    output_dir.mkdir(parents=True, exist_ok=True)

    filepath = output_dir / "dana_rentals_all.json"
    with open(filepath, "w") as f:
        json.dump(all_listings, f, indent=2)

    print(f"Saved {len(all_listings)} listings to {filepath}")
    return filepath
