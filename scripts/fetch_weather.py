#!/usr/bin/env python3
"""Fetch weather data for all unique zip codes in the database."""

import json
import logging
from pathlib import Path

from src.clients.weather_client import WeatherClient
from src.database import ListingDatabase

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def main():
    db = ListingDatabase()
    weather_client = WeatherClient()

    # Get all unique zip codes with coordinates
    cursor = db.conn.cursor()
    cursor.execute(
        """
        SELECT DISTINCT zip_code, latitude, longitude
        FROM listings
        WHERE zip_code IS NOT NULL
          AND latitude IS NOT NULL
          AND longitude IS NOT NULL
        ORDER BY zip_code
    """
    )

    zip_data = cursor.fetchall()

    logger.info(f"Found {len(zip_data)} unique zip codes with coordinates")
    logger.info("")

    weather_by_zip = {}
    success_count = 0
    failed_count = 0

    for i, (zip_code, lat, lon) in enumerate(zip_data, 1):
        logger.info(f"[{i}/{len(zip_data)}] ZIP {zip_code}")
        logger.info(f"  Coords: {lat:.6f}, {lon:.6f}")

        # Fetch weather data
        weather = weather_client.get_climate_data(lat, lon, zip_code)

        if weather:
            weather_by_zip[zip_code] = weather

            # Log summary
            logger.info(
                f"  ✓ Annual: {weather['annual_avg_high']:.1f}°F high, "
                f"{weather['annual_avg_low']:.1f}°F low, "
                f"{weather['annual_precipitation']:.1f}\" rain"
            )

            # Log monthly summary (just warmest and coldest months)
            highs = weather["monthly_avg_high"]
            if all(h is not None for h in highs):
                warmest_month = highs.index(max(highs)) + 1
                coldest_month = highs.index(min(highs)) + 1
                month_names = [
                    "Jan",
                    "Feb",
                    "Mar",
                    "Apr",
                    "May",
                    "Jun",
                    "Jul",
                    "Aug",
                    "Sep",
                    "Oct",
                    "Nov",
                    "Dec",
                ]
                logger.info(
                    f"  → Warmest: {month_names[warmest_month-1]} "
                    f"({highs[warmest_month-1]:.1f}°F), "
                    f"Coldest: {month_names[coldest_month-1]} "
                    f"({highs[coldest_month-1]:.1f}°F)"
                )

            success_count += 1
        else:
            logger.warning("  ✗ Failed to get weather data")
            failed_count += 1

        logger.info("")

    # Save consolidated weather data
    weather_file = Path("weather_by_zip.json")
    with open(weather_file, "w") as f:
        json.dump(weather_by_zip, f, indent=2)

    logger.info("=" * 60)
    logger.info("Weather Data Fetch Complete")
    logger.info("=" * 60)
    logger.info(f"Total zip codes: {len(zip_data)}")
    logger.info(f"Success: {success_count}")
    logger.info(f"Failed: {failed_count}")
    logger.info(f"Data saved to: {weather_file}")

    # Calculate cache stats
    cache_dir = Path(".weather_cache")
    if cache_dir.exists():
        cache_files = list(cache_dir.glob("*.json"))
        cache_size = sum(f.stat().st_size for f in cache_files)
        logger.info("")
        logger.info("Cache Statistics:")
        logger.info(f"  Cache entries: {len(cache_files)}")
        logger.info(f"  Cache size: {cache_size / (1024 * 1024):.2f} MB")

    db.close()
    return 0


if __name__ == "__main__":
    exit(main())
