"""Tests for data quality checker."""

from src.data_quality import DataQualityChecker


def test_check_quality_good_data():
    # Use new short column names: $, Bed, Bath, Sqft, Dog, Score
    rows = [
        {"$": "1800", "Bed": "2", "Bath": "1", "Sqft": "900", "Dog": "4", "Score": "4"},
        {
            "$": "2000",
            "Bed": "3",
            "Bath": "2",
            "Sqft": "1200",
            "Dog": "3",
            "Score": "3.5",
        },
    ]
    stats = DataQualityChecker.check(rows)
    assert stats["quality_pct"] == 100.0
    assert len(stats["issues"]) == 0


def test_check_quality_missing_data():
    rows = [
        {"$": "1800", "Bed": "", "Bath": "1", "Sqft": "", "Dog": "4", "Score": "4"},
        {"$": "", "Bed": "3", "Bath": "", "Sqft": "1200", "Dog": "", "Score": ""},
    ]
    stats = DataQualityChecker.check(rows)
    assert stats["quality_pct"] < 100.0
    assert len(stats["issues"]) > 0


def test_check_quality_none_values():
    rows = [
        {"$": "None", "Bed": "2", "Bath": "1", "Sqft": "900", "Dog": "0", "Score": "4"},
    ]
    stats = DataQualityChecker.check(rows)
    # "None" string and "0" should be counted as missing
    assert stats["columns"]["$"]["pct"] == 0.0


def test_check_quality_empty_rows():
    stats = DataQualityChecker.check([])
    assert stats["quality_pct"] == 0
    assert "No rows" in stats["issues"][0]
