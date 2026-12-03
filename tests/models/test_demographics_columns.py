"""Test demographics columns exist in listing model."""

from src.models.db_models import ListingModel


def test_listing_has_demographics_columns():
    """Test ListingModel has demographics percentage columns."""
    columns = {c.name for c in ListingModel.__table__.columns}

    assert "census_tract" in columns
    assert "white_pct" in columns
    assert "black_pct" in columns
    assert "asian_pct" in columns
    assert "hispanic_pct" in columns
