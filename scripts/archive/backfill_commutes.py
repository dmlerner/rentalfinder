#!/usr/bin/env python3
"""Backfill all commute times for existing listings."""

import sys

sys.path.insert(0, '.')

import logging

from src.clients.distance_client import calculate_all_commutes
from src.database import ListingDatabase

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def main():
    with open('google_maps_api_key.txt') as f:
        api_key = f.read().strip()

    db = ListingDatabase()
    listings = db.get_listings()

    # Find listings with coordinates but missing commute data
    to_update = []
    for l in listings:
        lat, lon = l.get('latitude'), l.get('longitude')
        if not (lat and lon):
            continue
        # Need update if missing any commute
        if not all([l.get('drive_time_minutes'),
                    l.get('drive_time_oakdale'),
                    l.get('drive_time_pine_hills')]):
            to_update.append(l)

    logger.info(f"Found {len(to_update)} listings needing commute backfill")

    updated = 0
    for i, listing in enumerate(to_update):
        coords = (listing['latitude'], listing['longitude'])

        try:
            commutes = calculate_all_commutes(coords, api_key)

            listing['drive_time_minutes'] = commutes.get('work', {}).get('minutes')
            listing['drive_time_oakdale'] = commutes.get('oakdale', {}).get('minutes')
            listing['drive_time_pine_hills'] = commutes.get('pine_hills', {}).get('minutes')

            db.insert_listing(listing)
            updated += 1

            if (i + 1) % 10 == 0:
                logger.info(f"Progress: {i+1}/{len(to_update)}")

        except Exception as e:
            logger.error(f"Error for {listing.get('url')}: {e}")

    logger.info(f"Backfill complete. Updated {updated} listings.")


if __name__ == '__main__':
    main()
