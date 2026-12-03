"""Link units to their parent buildings."""

import sqlite3
from typing import Any


def link_units_to_buildings(db_path: str = "listings.db") -> dict[str, Any]:
    """Link orphan units to their parent buildings.

    Matches units to buildings by:
    1. Same building_name
    2. URL prefix matching (unit URL starts with building URL)

    Returns:
        Stats dict with counts
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    stats = {"units_linked": 0, "buildings_found": 0}

    # Get all buildings
    cursor.execute("""
        SELECT id, listing_id, url, building_name, address
        FROM listings
        WHERE listing_type = 'building' OR is_building_page = 1
    """)
    buildings = cursor.fetchall()
    stats["buildings_found"] = len(buildings)

    for bldg_id, bldg_listing_id, bldg_url, bldg_name, bldg_addr in buildings:
        # Find units with matching building_name that don't have building_id set
        cursor.execute("""
            UPDATE listings
            SET building_id = ?
            WHERE listing_type = 'unit'
              AND building_id IS NULL
              AND building_name = ?
        """, (bldg_id, bldg_name))

        stats["units_linked"] += cursor.rowcount

        # Also match by URL prefix (units often have URL#unit_num)
        if bldg_url:
            base_url = bldg_url.split("#")[0].rstrip("/")
            cursor.execute("""
                UPDATE listings
                SET building_id = ?
                WHERE listing_type = 'unit'
                  AND building_id IS NULL
                  AND url LIKE ?
            """, (bldg_id, f"{base_url}%"))

            stats["units_linked"] += cursor.rowcount

    # Propagate drive_folder_url from buildings to newly linked units
    cursor.execute("""
        UPDATE listings
        SET drive_folder_url = (
            SELECT b.drive_folder_url FROM listings b
            WHERE b.id = listings.building_id
            AND b.drive_folder_url IS NOT NULL AND b.drive_folder_url != ''
        )
        WHERE listing_type = 'unit'
          AND (drive_folder_url IS NULL OR drive_folder_url = '')
          AND building_id IS NOT NULL
    """)
    stats["drive_urls_inherited"] = cursor.rowcount

    conn.commit()
    conn.close()

    return stats
