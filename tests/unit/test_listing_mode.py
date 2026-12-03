"""Tests for the listing_mode literal & helpers."""

import pytest

from src.models.listing_mode import (
    ALL_MODES,
    BUY,
    RENT,
    SOLD,
    is_valid_mode,
    parse_mode,
)


def test_all_modes_constant_lists_three_values():
    assert set(ALL_MODES) == {"rent", "buy", "sold"}


def test_module_exposes_canonical_mode_constants():
    assert RENT == "rent"
    assert BUY == "buy"
    assert SOLD == "sold"


def test_is_valid_mode_accepts_known():
    assert is_valid_mode("rent")
    assert is_valid_mode("buy")
    assert is_valid_mode("sold")


def test_is_valid_mode_rejects_unknown():
    assert not is_valid_mode("lease")
    assert not is_valid_mode("")
    assert not is_valid_mode(None)


def test_parse_mode_normalizes_case_and_whitespace():
    assert parse_mode("  RENT  ") == "rent"
    assert parse_mode("Sold") == "sold"


def test_parse_mode_rejects_invalid():
    with pytest.raises(ValueError, match="invalid listing_mode"):
        parse_mode("foo")
