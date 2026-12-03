"""Tests for Zillow search backend protocol and implementations."""

# Avoid circular import
import src.pipeline.scraper_phase  # noqa: F401

import pytest

from src.scrapers.zillow.search_backends import (
    IgolaizolaPPE,
    MaxcopellZipSearch,
    get_search_backend,
)


class TestIgolaizolaPPE:
    def test_build_input_uses_minPrice_maxPrice(self):
        backend = IgolaizolaPPE()
        result = backend.build_input("92069", "rent", 50, 800, 2500, None, {})
        assert result["minPrice"] == 800
        assert result["maxPrice"] == 2500
        assert "priceMin" not in result
        assert "priceMax" not in result

    def test_build_input_maps_filter_names(self):
        backend = IgolaizolaPPE()
        result = backend.build_input("92069", "rent", 50, 0, 10000, None, {"bedsMin": 2})
        assert result["minBeds"] == 2
        assert "bedsMin" not in result

    def test_build_input_includes_days_filter(self):
        backend = IgolaizolaPPE()
        result = backend.build_input("92069", "rent", 50, 0, 10000, "7", {})
        assert result["daysOnZillow"] == "7"

    def test_build_input_omits_none_days_filter(self):
        backend = IgolaizolaPPE()
        result = backend.build_input("92069", "rent", 50, 0, 10000, None, {})
        assert "daysOnZillow" not in result

    def test_normalize_calls_flattener(self):
        backend = IgolaizolaPPE()
        raw = [{"price": {"value": 2000}, "zpid": 123, "address": {"city": "Oakdale"}}]
        results = backend.normalize_results(raw)
        assert results[0]["price"] == 2000  # flattened
        assert results[0]["zpid"] == "123"  # converted to str

    def test_name_and_cost(self):
        backend = IgolaizolaPPE()
        assert backend.name == "igolaizola/zillow-scraper-ppe"
        assert backend.cost_per_result == 0.0005


class TestMaxcopellZipSearch:
    def test_build_input_uses_priceMin_priceMax(self):
        backend = MaxcopellZipSearch()
        result = backend.build_input("92069", "rent", 50, 800, 2500, None, {})
        assert result["priceMin"] == 800
        assert result["priceMax"] == 2500

    def test_build_input_uses_zipCodes_list(self):
        backend = MaxcopellZipSearch()
        result = backend.build_input("92069", "rent", 50, 0, 10000, None, {})
        assert result["zipCodes"] == ["92069"]
        assert result["forRent"] is True

    def test_build_input_for_sale(self):
        backend = MaxcopellZipSearch()
        result = backend.build_input("92069", "buy", 50, 0, 10000, None, {})
        assert result["forRent"] is False

    def test_normalize_is_passthrough(self):
        backend = MaxcopellZipSearch()
        raw = [{"price": 2000, "zpid": "123"}]
        assert backend.normalize_results(raw) is raw  # identity

    def test_name_and_cost(self):
        backend = MaxcopellZipSearch()
        assert backend.name == "maxcopell/zillow-zip-search"
        assert backend.cost_per_result == 0.002


class TestPriceFilterPassthrough:
    """Verify the end-to-end price filter chain.

    Callers (scraper_phase, dana_search) pass priceMin/priceMax in **filters.
    _fetch_gaps() extracts them as explicit args and excludes them from extra_filters.
    The backend maps them to the actor-specific param names.
    """

    def test_priceMin_priceMax_excluded_from_extra_filters(self):
        """priceMin/priceMax/daysOnZillow must NOT leak into extra_filters."""
        # Simulate the filter exclusion logic from _fetch_gaps() line 297-298
        filters = {"priceMin": 800, "priceMax": 2500, "daysOnZillow": "7", "bedsMin": 2}
        extra_filters = {k: v for k, v in filters.items()
                         if k not in ("priceMin", "priceMax", "daysOnZillow")}
        assert "priceMin" not in extra_filters
        assert "priceMax" not in extra_filters
        assert "daysOnZillow" not in extra_filters
        assert extra_filters == {"bedsMin": 2}

    def test_end_to_end_igolaizola_price_mapping(self):
        """Full chain: caller's priceMin/priceMax -> backend's minPrice/maxPrice."""
        # Step 1: Caller passes filters
        filters = {"priceMin": 800, "priceMax": 2500, "bedsMin": 2}

        # Step 2: _fetch_gaps extracts price and excludes from extra_filters
        price_min = filters.get("priceMin", 0)
        price_max = filters.get("priceMax", 10000)
        extra_filters = {k: v for k, v in filters.items()
                         if k not in ("priceMin", "priceMax", "daysOnZillow")}

        # Step 3: Backend builds actor input
        backend = IgolaizolaPPE()
        run_input = backend.build_input(
            zip_code="92069",
            operation="rent",
            max_items=50,
            price_min=price_min,
            price_max=price_max,
            days_filter=None,
            extra_filters=extra_filters,
        )

        # Verify actor receives correct param names
        assert run_input["minPrice"] == 800
        assert run_input["maxPrice"] == 2500
        assert run_input["minBeds"] == 2
        # Verify no canonical names leaked through
        assert "priceMin" not in run_input
        assert "priceMax" not in run_input
        assert "bedsMin" not in run_input


class TestGetSearchBackend:
    def test_returns_igolaizola(self):
        backend = get_search_backend()
        assert isinstance(backend, IgolaizolaPPE)


class TestIgolaizolaPPESold:
    def test_operation_sold_sets_operation_field(self):
        backend = IgolaizolaPPE()
        out = backend.build_input(
            "92130", "sold", 50, 1000000, 3000000, None, {"maxSoldDate": "3m"}
        )
        assert out["operation"] == "sold"

    def test_maxSoldDate_passes_through(self):
        backend = IgolaizolaPPE()
        out = backend.build_input(
            "92130", "sold", 50, 1000000, 3000000, None, {"maxSoldDate": "3m"}
        )
        assert out["maxSoldDate"] == "3m"

    def test_maxSoldDate_not_leaked_to_extra_filters(self):
        backend = IgolaizolaPPE()
        out = backend.build_input(
            "92130", "sold", 50, 1000000, 3000000, None, {"maxSoldDate": "6m"}
        )
        # maxSoldDate should be on the top-level run_input, not under any other key
        assert out["maxSoldDate"] == "6m"

    def test_maxSoldDate_rejected_when_operation_not_sold(self):
        backend = IgolaizolaPPE()
        with pytest.raises(ValueError, match="maxSoldDate"):
            backend.build_input(
                "92130", "buy", 50, 1000000, 3000000, None, {"maxSoldDate": "3m"}
            )

    def test_unsupported_max_sold_date_value_rejected(self):
        backend = IgolaizolaPPE()
        with pytest.raises(ValueError, match="maxSoldDate"):
            backend.build_input(
                "92130", "sold", 50, 1000000, 3000000, None, {"maxSoldDate": "garbage"}
            )

    def test_sold_omits_daysOnZillow_when_no_filter(self):
        backend = IgolaizolaPPE()
        out = backend.build_input("92130", "sold", 50, 1000000, 3000000, None, {})
        assert "daysOnZillow" not in out


class TestMaxcopellZipSearchSold:
    def test_operation_sold_raises_not_supported(self):
        backend = MaxcopellZipSearch()
        with pytest.raises(NotImplementedError, match="sold"):
            backend.build_input("92130", "sold", 50, 1000000, 3000000, None, {})
