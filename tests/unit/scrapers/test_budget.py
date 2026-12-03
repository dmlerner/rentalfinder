"""Unit tests for spend tracking and SpendLimitExceeded enforcement.

Critical safety net: prevents accidental Apify overspend. Whatever the
business logic looks like elsewhere, these primitives must always trip.
"""

import pytest

# Avoid circular import (same workaround used in test_search_backends.py)
import src.pipeline.scraper_phase  # noqa: F401

from src.scrapers.zillow import budget


@pytest.fixture(autouse=True)
def reset_spend():
    budget.reset_session_spend()
    yield
    budget.reset_session_spend()


def test_session_spend_starts_at_zero():
    assert budget.get_session_spend() == 0.0


def test_track_spend_accumulates():
    budget.track_spend(0.10)
    budget.track_spend(0.05)
    assert budget.get_session_spend() == pytest.approx(0.15)


def test_track_spend_unlimited_never_raises():
    budget.track_spend(100.0, max_spend=None)
    budget.track_spend(100.0, max_spend=None)
    assert budget.get_session_spend() == pytest.approx(200.0)


def test_track_spend_raises_when_over_limit():
    with pytest.raises(budget.SpendLimitExceeded) as exc:
        budget.track_spend(0.20, max_spend=0.10)
    assert exc.value.limit == pytest.approx(0.10)
    assert exc.value.spent >= 0.20


def test_track_spend_raises_when_at_limit_exactly():
    with pytest.raises(budget.SpendLimitExceeded):
        budget.track_spend(0.10, max_spend=0.10)


def test_remaining_budget_unlimited():
    assert budget.get_remaining_budget(None) is None


def test_remaining_budget_decreases_with_spend():
    assert budget.get_remaining_budget(1.00) == pytest.approx(1.00)
    budget.track_spend(0.30)
    assert budget.get_remaining_budget(1.00) == pytest.approx(0.70)


def test_remaining_budget_clamps_to_zero_after_overspend():
    try:
        budget.track_spend(2.00, max_spend=1.00)
    except budget.SpendLimitExceeded:
        pass
    assert budget.get_remaining_budget(1.00) == 0


def test_affordable_listings_unlimited():
    assert budget.get_affordable_listings(None) is None


def test_affordable_listings_caps_at_remaining():
    affordable = budget.get_affordable_listings(1.00)
    assert isinstance(affordable, int)
    assert affordable >= 1
    expected = int(1.00 / budget.COST_PER_LISTING)
    assert affordable == expected


def test_reset_session_spend_zeroes_counter():
    budget.track_spend(0.50)
    budget.reset_session_spend()
    assert budget.get_session_spend() == 0.0
    # And does not raise on next track even if a tiny budget is given
    budget.track_spend(0.001, max_spend=0.10)


def test_spend_limit_exceeded_message_includes_amounts():
    with pytest.raises(budget.SpendLimitExceeded) as exc:
        budget.track_spend(0.50, max_spend=0.25)
    msg = str(exc.value)
    assert "0.5" in msg or "0.50" in msg
    assert "0.25" in msg


def test_tiny_budget_blocks_api_call_in_search():
    """End-to-end: a max_spend below one listing's cost must abort before any API call.

    This is the safety contract for the entire pipeline — verify the
    scraper bails out via SpendLimitExceeded before any Apify token is
    spent when caps are too tight to afford even one listing.
    """
    from unittest.mock import patch

    from src.scrapers.zillow.search import _fetch_gaps

    # Pretend we already spent up to the cap; one listing costs > $0.0001.
    tiny_cap = 0.0001
    assert budget.get_affordable_listings(tiny_cap) == 0

    sentinel = {"called": False}

    def fail_if_called(_token):
        sentinel["called"] = True
        raise AssertionError("Apify client constructed despite tiny budget")

    with patch("src.scrapers.zillow.search.get_client", side_effect=fail_if_called):
        with pytest.raises(budget.SpendLimitExceeded):
            _fetch_gaps(
                gaps=[{"price_min": 1000000, "price_max": 2000000}],
                token="not-a-real-token",
                zip_code="92130",
                max_items=10,
                listing_mode="buy",
                filters={},
                listing_cache=_FakeListingCache(),
                normalize_zillow_listing=lambda x, **kw: x,
                dry_run=False,
                max_spend=tiny_cap,
            )

    assert sentinel["called"] is False, "Apify client was constructed — cap did not fire in time"


class _FakeListingCache:
    def get_incremental_days_filter(self, *_args, **_kw):
        return None

    def get_last_search_time(self, *_args, **_kw):
        return None
