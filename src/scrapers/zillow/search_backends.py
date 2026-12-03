"""Pluggable search backends for Zillow Apify actors.

Each backend knows how to:
1. Build the actor-specific input dict (build_input)
2. Normalize raw results into the flat format our pipeline expects (normalize_results)

To swap actors, change get_search_backend() at the bottom of this file.
"""

from __future__ import annotations

from typing import Any, Protocol

from src.scrapers.zillow.igolaizola_flattener import flatten_igolaizola_result


class SearchBackend(Protocol):
    """Protocol for Zillow search backends."""

    name: str
    cost_per_result: float

    def build_input(
        self,
        zip_code: str,
        operation: str,
        max_items: int,
        price_min: int,
        price_max: int,
        days_filter: str | None,
        extra_filters: dict,
    ) -> dict: ...

    def normalize_results(self, raw_items: list[dict]) -> list[dict]: ...


class IgolaizolaPPE:
    """igolaizola/zillow-scraper-ppe - $0.50/1K results."""

    name = "igolaizola/zillow-scraper-ppe"
    cost_per_result = 0.0005

    # Map our canonical filter names to igolaizola's names
    _FILTER_MAP = {
        "bedsMin": "minBeds",
        "bedsMax": "maxBeds",
        "bathsMin": "minBaths",
    }

    # Allowed values per the actor's documented `maxSoldDate` field
    _VALID_MAX_SOLD_DATE = frozenset(
        {"", "1d", "1w", "2w", "1m", "3m", "6m", "1y", "2y", "3y"}
    )

    def build_input(
        self,
        zip_code: str,
        operation: str,
        max_items: int,
        price_min: int,
        price_max: int,
        days_filter: str | None,
        extra_filters: dict,
    ) -> dict:
        run_input: dict[str, Any] = {
            "location": zip_code,
            "operation": operation,
            "maxItems": max_items,
            "minPrice": price_min,
            "maxPrice": price_max,
        }
        if days_filter is not None:
            run_input["daysOnZillow"] = days_filter

        # Validate and pass through sold-mode-only fields before the generic loop.
        filters = dict(extra_filters)
        if "maxSoldDate" in filters:
            value = filters.pop("maxSoldDate")
            if operation != "sold":
                raise ValueError(
                    f"maxSoldDate is only valid when operation='sold' "
                    f"(got operation={operation!r})"
                )
            if value not in self._VALID_MAX_SOLD_DATE:
                raise ValueError(
                    f"unsupported maxSoldDate value {value!r} "
                    f"(allowed: {sorted(self._VALID_MAX_SOLD_DATE)})"
                )
            run_input["maxSoldDate"] = value

        for k, v in filters.items():
            mapped = self._FILTER_MAP.get(k, k)
            run_input[mapped] = v
        return run_input

    def normalize_results(self, raw_items: list[dict]) -> list[dict]:
        return [flatten_igolaizola_result(item) for item in raw_items]


class MaxcopellZipSearch:
    """maxcopell/zillow-zip-search - $2/1K results. For reversibility."""

    name = "maxcopell/zillow-zip-search"
    cost_per_result = 0.002

    def build_input(
        self,
        zip_code: str,
        operation: str,
        max_items: int,
        price_min: int,
        price_max: int,
        days_filter: str | None,
        extra_filters: dict,
    ) -> dict:
        if operation == "sold":
            raise NotImplementedError(
                "MaxcopellZipSearch does not support sold listings; "
                "switch to IgolaizolaPPE for sold scrapes."
            )
        run_input: dict[str, Any] = {
            "zipCodes": [zip_code],
            "forRent": operation == "rent",
            "maxItems": max_items,
            "priceMin": price_min,
            "priceMax": price_max,
        }
        if days_filter is not None:
            run_input["daysOnZillow"] = days_filter
        for k, v in extra_filters.items():
            run_input[k] = v
        return run_input

    def normalize_results(self, raw_items: list[dict]) -> list[dict]:
        return raw_items  # maxcopell output is already flat


def get_search_backend() -> SearchBackend:
    """Get the active search backend. Change this to swap actors."""
    return IgolaizolaPPE()
