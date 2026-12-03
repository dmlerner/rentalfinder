"""Tests for unit-building linker."""

import os
import sqlite3
import tempfile

import pytest


class TestUnitLinker:
    """Tests for linking units to their parent buildings."""

    @pytest.fixture
    def temp_db(self):
        """Create temp database with test data."""
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)

        conn = sqlite3.connect(path)
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE listings (
                id INTEGER PRIMARY KEY,
                listing_id TEXT UNIQUE,
                url TEXT,
                address TEXT,
                building_name TEXT,
                listing_type TEXT,
                is_building_page BOOLEAN,
                building_id INTEGER,
                drive_folder_url TEXT
            )
        """)

        # Insert a building
        cursor.execute("""
            INSERT INTO listings (listing_id, url, address, building_name, listing_type, is_building_page)
            VALUES ('bldg_1', 'http://zillow.com/b/sunset-apts', '100 Sunset Blvd', 'Sunset Apartments', 'building', 1)
        """)

        # Insert units that belong to this building (same building_name)
        cursor.execute("""
            INSERT INTO listings (listing_id, url, address, building_name, listing_type, is_building_page)
            VALUES ('unit_1', 'http://zillow.com/b/sunset-apts#101', '100 Sunset Blvd 101', 'Sunset Apartments', 'unit', 0)
        """)
        cursor.execute("""
            INSERT INTO listings (listing_id, url, address, building_name, listing_type, is_building_page)
            VALUES ('unit_2', 'http://zillow.com/b/sunset-apts#102', '100 Sunset Blvd 102', 'Sunset Apartments', 'unit', 0)
        """)

        conn.commit()

        yield path, conn

        conn.close()
        os.unlink(path)

    def test_link_units_to_buildings(self, temp_db):
        """link_units_to_buildings should set building_id on units."""
        from src.pipeline.units.linker import link_units_to_buildings

        path, conn = temp_db

        stats = link_units_to_buildings(path)

        assert stats["units_linked"] >= 2

        cursor = conn.cursor()
        cursor.execute("SELECT building_id FROM listings WHERE listing_id = 'unit_1'")
        row = cursor.fetchone()
        assert row[0] == 1  # Should be linked to building id=1

    def test_link_units_inherits_drive_folder_url(self, temp_db):
        """link_units_to_buildings should copy drive_folder_url from building to units."""
        from src.pipeline.units.linker import link_units_to_buildings

        path, conn = temp_db
        cursor = conn.cursor()

        # Give the building a drive_folder_url
        cursor.execute(
            "UPDATE listings SET drive_folder_url = ? WHERE listing_id = 'bldg_1'",
            ("https://drive.google.com/drive/folders/abc123",),
        )
        conn.commit()

        stats = link_units_to_buildings(path)

        assert stats["drive_urls_inherited"] >= 2

        cursor.execute(
            "SELECT drive_folder_url FROM listings WHERE listing_id = 'unit_1'"
        )
        row = cursor.fetchone()
        assert row[0] == "https://drive.google.com/drive/folders/abc123"

    def test_link_units_does_not_overwrite_existing_drive_url(self, temp_db):
        """link_units_to_buildings should not overwrite existing drive_folder_url on units."""
        from src.pipeline.units.linker import link_units_to_buildings

        path, conn = temp_db
        cursor = conn.cursor()

        cursor.execute(
            "UPDATE listings SET drive_folder_url = ? WHERE listing_id = 'bldg_1'",
            ("https://drive.google.com/drive/folders/building",),
        )
        cursor.execute(
            "UPDATE listings SET drive_folder_url = ? WHERE listing_id = 'unit_1'",
            ("https://drive.google.com/drive/folders/existing",),
        )
        conn.commit()

        link_units_to_buildings(path)

        cursor.execute(
            "SELECT drive_folder_url FROM listings WHERE listing_id = 'unit_1'"
        )
        row = cursor.fetchone()
        assert row[0] == "https://drive.google.com/drive/folders/existing"
