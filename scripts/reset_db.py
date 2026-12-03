#!/usr/bin/env python3
"""Reset the listings database to start fresh with Apify data."""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import ListingDatabase


def main():
    """Clear all listings from database."""
    import argparse

    parser = argparse.ArgumentParser(description="Reset listings database")
    parser.add_argument("--force", "-f", action="store_true", help="Skip confirmation")
    parser.add_argument("--stats", "-s", action="store_true", help="Show stats only, don't delete")
    args = parser.parse_args()

    db = ListingDatabase()

    # Get current stats
    listings = db.get_listings()
    print(f"Current listings in database: {len(listings)}")

    if listings:
        # Count by source
        sources = {}
        for l in listings:
            s = l.get("source", "unknown")
            sources[s] = sources.get(s, 0) + 1
        print("By source:")
        for source, count in sorted(sources.items()):
            print(f"  {source}: {count}")

    if args.stats:
        return

    if not listings:
        print("Database is already empty.")
        return

    # Confirm
    if not args.force:
        response = input("\nAre you sure you want to DELETE ALL listings? (type 'yes' to confirm): ")
        if response.lower() != "yes":
            print("Aborted.")
            return

    # Clear the table
    db.conn.execute("DELETE FROM listings")
    db.conn.commit()

    # Verify
    remaining = db.get_listings()
    print(f"\nListings after clear: {len(remaining)}")
    print("Database reset complete. Run pipeline to fetch fresh Apify data.")


if __name__ == "__main__":
    main()
