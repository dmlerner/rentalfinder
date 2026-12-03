"""Tests for the Sales-tab sold-listings sheet builder."""

from src.pipeline.output.sold_sheet_builder import (
    SOLD_PREFIX_COLUMNS,
    SOLD_SHEET_COLUMNS,
    build_sold_sheet_rows,
    get_sold_sheet_columns,
)


def _sold(**overrides):
    base = {
        "address": "1 Foo St",
        "city": "Carmel Valley",
        "zip_code": "92130",
        "bedrooms": 4,
        "bathrooms": 3,
        "sqft": 2400,
        "price": 1950000,
        "sold_price": 1850000,
        "sold_date": "2026-03-15",
        "days_on_market": 18,
        "original_list_price": 1950000,
        "url": "https://www.zillow.com/homedetails/1-foo-st/12345_zpid/",
        "listing_mode": "sold",
    }
    base.update(overrides)
    return base


def test_prefix_columns_lead_sales_schema():
    # The "sold transaction" columns must come first so the tab reads like a sale ledger.
    assert SOLD_PREFIX_COLUMNS[:3] == ["Sold Date", "Sold Price", "$/Sqft"]
    assert "Original List" in SOLD_PREFIX_COLUMNS
    assert "Days on Market" in SOLD_PREFIX_COLUMNS
    assert "GS" in SOLD_PREFIX_COLUMNS


def test_sales_columns_mirror_listings_columns_minus_status():
    # Sales tab should carry the same scoring view the user sees on Listings,
    # with Status/Rating/State dropped since sold homes aren't actionable.
    user_columns = [
        "Address", "Rating", "State", "URL", "City", "$",
        "Look", "Dog", "Score", "AI", "Status",
    ]
    cols = get_sold_sheet_columns(user_columns)
    # Prefix columns lead.
    assert cols[: len(SOLD_PREFIX_COLUMNS)] == SOLD_PREFIX_COLUMNS
    # Per-listing scoring view follows.
    assert "Score" in cols
    assert "Look" in cols
    assert "AI" in cols
    # Non-applicable columns are dropped.
    assert "Status" not in cols
    assert "Rating" not in cols
    assert "State" not in cols


def test_builds_one_row_per_listing_with_all_prefix_columns():
    rows = build_sold_sheet_rows([_sold()])
    assert len(rows) == 1
    row = rows[0]
    for col in SOLD_PREFIX_COLUMNS:
        assert col in row, f"missing prefix column: {col}"


def test_full_scoring_columns_present_on_row():
    # Each row also carries the standard Listings-tab scoring columns so the
    # user can compare sold homes to active inventory on the same axes.
    rows = build_sold_sheet_rows([_sold()])
    row = rows[0]
    for col in ["Address", "URL", "$", "Sqft", "Look", "Schools", "Score", "AI"]:
        assert col in row, f"missing scoring column: {col}"


def test_dollar_formatting_for_sold_price():
    rows = build_sold_sheet_rows([_sold(sold_price=1850000)])
    assert rows[0]["Sold Price"] == "$1,850,000"


def test_price_per_sqft_rounded():
    rows = build_sold_sheet_rows([_sold(sold_price=1850000, sqft=2400)])
    # 1850000 / 2400 = 770.83 -> $771/sqft
    assert rows[0]["$/Sqft"] == "$771"


def test_sorted_by_sold_date_descending():
    listings = [
        _sold(sold_date="2026-01-10", address="Older"),
        _sold(sold_date="2026-04-01", address="Newest"),
        _sold(sold_date="2026-02-20", address="Middle"),
    ]
    rows = build_sold_sheet_rows(listings)
    # The Address column is a hyperlink formula; substring-match the visible name.
    def _name(r):
        a = r["Address"]
        for tag in ("Older", "Newest", "Middle"):
            if tag in a:
                return tag
        return ""

    assert [_name(r) for r in rows] == ["Newest", "Middle", "Older"]


def test_missing_sold_date_sorts_last():
    listings = [
        _sold(sold_date="", address="Unknown"),
        _sold(sold_date="2026-03-01", address="Known"),
    ]
    rows = build_sold_sheet_rows(listings)
    assert "Known" in rows[0]["Address"]
    assert "Unknown" in rows[1]["Address"]


def test_greatschools_rendered_compactly_in_gs_column():
    # `Schools` carries the CAASPP-based 0-100 score (same as Listings tab);
    # `GS` carries the level-by-level rating display.
    listing = _sold(
        schools_json=(
            '[{"level":"Elementary","rating":8,"name":"X ES"},'
            '{"level":"Middle","rating":6,"name":"Y MS"},'
            '{"level":"High","rating":9,"name":"Z HS"}]'
        )
    )
    rows = build_sold_sheet_rows([listing])
    assert rows[0]["GS"] == "ES:8 / MS:6 / HS:9"


def test_missing_price_or_sqft_yields_empty_per_sqft():
    rows = build_sold_sheet_rows([_sold(sqft=None)])
    assert rows[0]["$/Sqft"] == ""


def test_falls_back_to_price_when_sold_price_missing():
    """Listings cached before the sold_price field existed still render via `price`."""
    rows = build_sold_sheet_rows([_sold(sold_price=None, price=1750000)])
    assert rows[0]["Sold Price"] == "$1,750,000"


def test_ai_flag_reflects_claude_analyzed_status():
    """AI column shows checkmark when the listing has Claude analysis applied."""
    analyzed = _sold(analyzed_by="claude_image", aesthetics=85, dog_score=70)
    pending = _sold(analyzed_by=None)
    rows = build_sold_sheet_rows([analyzed, pending])
    by_addr = {r["Address"]: r for r in rows}
    # Both have the same address in this fixture; just check both AI values appear.
    ai_values = {r["AI"] for r in rows}
    assert ai_values == {"✓", ""}


def test_legacy_columns_constant_includes_prefix_and_scoring_cols():
    """Callers that import SOLD_SHEET_COLUMNS directly get a sensible default
    that mirrors the new prefix + scoring layout."""
    assert SOLD_SHEET_COLUMNS[: len(SOLD_PREFIX_COLUMNS)] == SOLD_PREFIX_COLUMNS
    assert "Score" in SOLD_SHEET_COLUMNS
    assert "AI" in SOLD_SHEET_COLUMNS
