"""Tests for Result type."""

import pytest
from src.domain_types.result import Result, Ok, Err


class TestResult:
    def test_ok_is_success(self):
        """Ok wraps successful value."""
        result: Result[int, str] = Ok(42)

        assert result.is_ok()
        assert not result.is_err()
        assert result.unwrap() == 42

    def test_err_is_failure(self):
        """Err wraps error value."""
        result: Result[int, str] = Err("not found")

        assert not result.is_ok()
        assert result.is_err()
        assert result.unwrap_err() == "not found"

    def test_unwrap_on_err_raises(self):
        """Unwrapping Err raises ValueError."""
        result: Result[int, str] = Err("oops")

        with pytest.raises(ValueError, match="oops"):
            result.unwrap()

    def test_unwrap_or_returns_default(self):
        """unwrap_or returns default for Err."""
        result: Result[int, str] = Err("not found")

        assert result.unwrap_or(0) == 0

    def test_map_transforms_ok(self):
        """map applies function to Ok value."""
        result: Result[int, str] = Ok(5)
        doubled = result.map(lambda x: x * 2)

        assert doubled.unwrap() == 10

    def test_map_preserves_err(self):
        """map passes through Err unchanged."""
        result: Result[int, str] = Err("fail")
        doubled = result.map(lambda x: x * 2)

        assert doubled.is_err()
        assert doubled.unwrap_err() == "fail"
