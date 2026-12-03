"""Tests for the sold_comps pipeline phase wiring.

Validates that:
  1. PHASES list includes 'sold_comps' between update_sheet and verify_freshness.
  2. _phase_sold_comps is wired into the dispatch map.
  3. _phase_sold_comps no-ops when include_sold_comps=False.
  4. _phase_sold_comps no-ops when primary listing_mode is already 'sold'.
  5. _phase_sold_comps calls scrape_all_sources with listing_mode='sold' and
     the user's sold_lookback when include_sold_comps=True.
"""

from unittest.mock import MagicMock, patch

import pytest


def test_phases_list_orders_sold_comps_before_claude_and_sheet():
    """sold_comps scrapes sold listings into the DB; they then flow through
    claude_analysis (image-mode scoring) and finally render to the Sales tab
    via update_sheet. The phase order has to honor that data dependency.
    """
    from src.pipeline.checkpoint import PHASES
    assert "sold_comps" in PHASES
    assert PHASES.index("sold_comps") < PHASES.index("claude_analysis")
    assert PHASES.index("sold_comps") < PHASES.index("update_sheet")


@pytest.fixture
def stub_pipeline(monkeypatch):
    """Build a WeeklyPipeline-like object with the minimum surface area
    needed to exercise _phase_sold_comps in isolation."""
    from src.weekly_pipeline import WeeklyPipeline
    from src.user_config import UserConfig

    instance = WeeklyPipeline.__new__(WeeklyPipeline)
    instance.user_id = "test_user"
    instance.user_config = UserConfig(
        name="Test", email="t@example.com", sheet_id="kim",
        listing_mode="buy", budget_max=3000000,
        search_areas=["Carmel Valley"],
        include_sold_comps=False,
        sold_lookback="3m",
    )
    instance.listing_mode = "buy"
    instance.sold_lookback = "3m"
    instance.max_spend = 0.50
    instance.zip_codes = ["92130"]
    instance.target_cities = ["Carmel Valley"]
    instance.errors = []
    instance.stats = {}
    instance.config = MagicMock()
    instance.config.google_credentials_path = "/fake/creds.json"
    instance.db = MagicMock()
    instance.db.get_listings.return_value = []
    return instance


def test_sold_comps_skips_when_not_opted_in(stub_pipeline):
    stub_pipeline.user_config.include_sold_comps = False
    with patch("src.weekly_pipeline.scrape_all_sources") as mock_scrape:
        stub_pipeline._phase_sold_comps()
        mock_scrape.assert_not_called()


def test_sold_comps_skips_when_already_in_sold_mode(stub_pipeline):
    stub_pipeline.user_config.include_sold_comps = True
    stub_pipeline.listing_mode = "sold"
    with patch("src.weekly_pipeline.scrape_all_sources") as mock_scrape:
        stub_pipeline._phase_sold_comps()
        mock_scrape.assert_not_called()


def test_sold_comps_invokes_scrape_with_sold_mode(stub_pipeline):
    stub_pipeline.user_config.include_sold_comps = True
    stub_pipeline.listing_mode = "buy"
    stub_pipeline.sold_lookback = "6m"
    with patch("src.weekly_pipeline.scrape_all_sources", return_value=([], [])) as mock_scrape, \
         patch("src.weekly_pipeline.SheetsClient") as mock_sheets_cls:
        mock_sheets_cls.return_value.update_from_rows.return_value = {"updated": 0}
        stub_pipeline._phase_sold_comps()
        mock_scrape.assert_called_once()
        kw = mock_scrape.call_args[1]
        assert kw["listing_mode"] == "sold"
        assert kw["sold_lookback"] == "6m"
        assert kw["max_spend"] == 0.50


def test_sold_comps_persists_scraped_listings_to_db(stub_pipeline):
    """The sold_comps phase only scrapes + persists into the DB. The Sales
    tab write happens later in _phase_update_sheet so the sold rows get
    Claude scores + utility data first.
    """
    stub_pipeline.user_config.include_sold_comps = True
    stub_pipeline.listing_mode = "buy"
    sold_record = {
        "url": "https://www.zillow.com/homedetails/x/12345_zpid/",
        "address": "1 Foo St",
        "city": "Carmel Valley",
        "sold_price": 1850000,
        "listing_mode": "sold",
    }
    with patch(
        "src.weekly_pipeline.scrape_all_sources",
        return_value=([sold_record], []),
    ):
        stub_pipeline._phase_sold_comps()
    stub_pipeline.db.insert_listing.assert_called_once_with(sold_record)
    assert stub_pipeline.stats["sold_comps_scraped"] == 1


def test_dispatch_map_includes_sold_comps():
    from src.weekly_pipeline import WeeklyPipeline
    instance = WeeklyPipeline.__new__(WeeklyPipeline)
    methods = instance._get_phase_methods()
    assert "sold_comps" in methods
    assert callable(methods["sold_comps"])
