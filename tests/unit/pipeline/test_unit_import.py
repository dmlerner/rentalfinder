"""Tests for unit import with building_id."""

import os
import sqlite3
import tempfile

import pytest


class TestUnitBuildingRelationship:
    """Tests for unit-building relationship."""

    @pytest.fixture
    def temp_db(self):
        """Create temp database with schema."""
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)

        conn = sqlite3.connect(path)
        cursor = conn.cursor()

        # Create minimal listings table
        cursor.execute("""
            CREATE TABLE listings (
                id INTEGER PRIMARY KEY,
                listing_id TEXT UNIQUE,
                source TEXT,
                title TEXT,
                building_name TEXT,
                address TEXT,
                city TEXT,
                state TEXT,
                zip_code TEXT,
                price REAL,
                bedrooms REAL,
                bathrooms REAL,
                sqft INTEGER,
                url TEXT,
                description TEXT,
                amenities TEXT,
                latitude REAL,
                longitude REAL,
                contact_phone TEXT,
                listing_type TEXT,
                is_building_page BOOLEAN,
                building_id INTEGER,
                created_at TEXT,
                first_seen_date TEXT,
                last_seen_date TEXT
            )
        """)
        conn.commit()

        yield path, conn, cursor

        conn.close()
        os.unlink(path)

    def test_insert_unit_without_building_id(self, temp_db):
        """Units without known building should have NULL building_id."""
        from src.pipeline.units.db_ops import insert_new_unit

        path, conn, cursor = temp_db

        building = {
            "building_name": "Test Building",
            "address": "123 Test St",
            "city": "Oakdale",
            "zipcode": "80001",
            "lat": 33.0,
            "lon": -117.0,
            "description": "Nice place",
            "amenities_str": "Pool",
            "phone": "555-1234",
        }

        insert_new_unit(
            cursor=cursor,
            listing_id="unit_abc123",
            unit_url="http://test.com/unit1",
            unit_num="101",
            price=1500,
            beds=2,
            baths=1.0,
            sqft=800,
            building=building,
        )
        conn.commit()

        cursor.execute("SELECT building_id FROM listings WHERE listing_id = ?", ("unit_abc123",))
        row = cursor.fetchone()
        assert row[0] is None  # No building_id yet

    def test_insert_unit_with_building_id(self, temp_db):
        """Units can be inserted with building_id."""
        from src.pipeline.units.db_ops import insert_new_unit

        path, conn, cursor = temp_db

        building = {
            "building_name": "Test Building",
            "address": "123 Test St",
            "city": "Oakdale",
            "zipcode": "80001",
            "lat": 33.0,
            "lon": -117.0,
            "description": "Nice place",
            "amenities_str": "Pool",
            "phone": "555-1234",
        }

        insert_new_unit(
            cursor=cursor,
            listing_id="unit_xyz789",
            unit_url="http://test.com/unit2",
            unit_num="102",
            price=1600,
            beds=2,
            baths=1.0,
            sqft=850,
            building=building,
            building_id=42,
        )
        conn.commit()

        cursor.execute("SELECT building_id FROM listings WHERE listing_id = ?", ("unit_xyz789",))
        row = cursor.fetchone()
        assert row[0] == 42
