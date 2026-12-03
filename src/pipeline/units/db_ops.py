# src/pipeline/units/db_ops.py
"""Database operations for unit import."""

import hashlib
import sqlite3
from datetime import date


def ensure_db_columns(cursor: sqlite3.Cursor, conn: sqlite3.Connection):
    """Ensure required columns exist in the listings table."""
    columns = [
        ("listing_type", "TEXT"),
        ("is_building_page", "BOOLEAN"),
        ("price_min", "REAL"),
        ("price_max", "REAL"),
    ]
    for col, col_type in columns:
        try:
            cursor.execute(f"ALTER TABLE listings ADD COLUMN {col} {col_type}")
        except sqlite3.OperationalError:
            pass  # Column exists
    conn.commit()


def update_existing_unit(
    cursor: sqlite3.Cursor,
    unit_url: str,
    price: int,
    beds: int | None,
    baths: float | None,
    sqft: int | None,
    building: dict,
):
    """Update an existing unit in the database."""
    cursor.execute(
        """
        UPDATE listings SET
            price = ?, bedrooms = ?, bathrooms = ?, sqft = ?,
            description = ?, amenities = ?,
            last_seen_date = ?,
            listing_type = 'unit'
        WHERE url = ?
    """,
        (
            price,
            beds,
            baths,
            sqft,
            building["description"],
            building["amenities_str"],
            date.today().isoformat(),
            unit_url,
        ),
    )


def insert_new_unit(
    cursor: sqlite3.Cursor,
    listing_id: str,
    unit_url: str,
    unit_num: str,
    price: int,
    beds: int | None,
    baths: float | None,
    sqft: int | None,
    building: dict,
    building_id: int | None = None,
):
    """Insert a new unit into the database."""
    today = date.today().isoformat()
    title = (
        f"{building['building_name']} - {unit_num}"
        if unit_num
        else building["building_name"]
    )
    address = (
        f"{building['address']} {unit_num}".strip() if unit_num else building["address"]
    )

    cursor.execute(
        """
        INSERT INTO listings (
            source, listing_id, title, building_name, address, city, state, zip_code,
            price, bedrooms, bathrooms, sqft, url, description, amenities,
            latitude, longitude, contact_phone, listing_type, is_building_page,
            building_id, created_at, first_seen_date, last_seen_date
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
        (
            "zillow",
            listing_id,
            title,
            building["building_name"],
            address,
            building["city"],
            "CA",
            building["zipcode"],
            price,
            beds,
            baths,
            sqft,
            unit_url,
            building["description"],
            building["amenities_str"],
            building["lat"],
            building["lon"],
            building["phone"],
            "unit",
            False,
            building_id,
            today,
            today,
            today,
        ),
    )


def process_unit(
    unit: dict,
    floor_plan: dict,
    building: dict,
    full_url: str,
    cursor: sqlite3.Cursor,
    max_price: int,
    min_sqft: int,
    stats: dict[str, int],
) -> bool:
    """Process a single unit from a floor plan.

    Returns:
        True if unit was imported/updated, False if skipped.
    """
    price = unit.get("price")
    sqft = unit.get("sqft") or floor_plan.get("sqft")
    unit_num = unit.get("unitNumber", "")
    unit_zpid = unit.get("zpid")
    beds = floor_plan.get("beds")
    baths = floor_plan.get("baths")

    # Apply filters
    if not price or price > max_price:
        stats["skipped_price"] += 1
        return False
    if sqft and sqft < min_sqft:
        stats["skipped_sqft"] += 1
        return False

    # Create unique identifiers
    unit_url = f"{full_url}#{unit_num}" if unit_num else full_url
    unique_key = f"{full_url}_{unit_num}_{unit_zpid}"
    listing_id = f"unit_{hashlib.md5(unique_key.encode()).hexdigest()[:12]}"

    # Check if exists
    cursor.execute("SELECT 1 FROM listings WHERE url = ?", (unit_url,))
    exists = cursor.fetchone() is not None

    if exists:
        update_existing_unit(cursor, unit_url, price, beds, baths, sqft, building)
        stats["units_updated"] += 1
    else:
        insert_new_unit(
            cursor, listing_id, unit_url, unit_num, price, beds, baths, sqft, building
        )
        stats["units_imported"] += 1

    return True
