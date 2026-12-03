"""Listing-mode literal and helpers — single source of truth for rent/buy/sold."""

from __future__ import annotations

from typing import Literal

ListingMode = Literal["rent", "buy", "sold"]

RENT: ListingMode = "rent"
BUY: ListingMode = "buy"
SOLD: ListingMode = "sold"

ALL_MODES: tuple[ListingMode, ...] = (RENT, BUY, SOLD)


def is_valid_mode(value: object) -> bool:
    """Return True if `value` is one of the canonical listing-mode strings."""
    return isinstance(value, str) and value in ALL_MODES


def parse_mode(raw: str) -> ListingMode:
    """Normalize and validate a user-supplied listing-mode string.

    Accepts surrounding whitespace and any case; rejects anything outside
    {rent, buy, sold} with a descriptive ValueError.
    """
    normalized = (raw or "").strip().lower()
    if not is_valid_mode(normalized):
        raise ValueError(
            f"invalid listing_mode: {raw!r} (must be one of {ALL_MODES})"
        )
    return normalized  # type: ignore[return-value]
