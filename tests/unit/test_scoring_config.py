"""Tests for scoring configuration."""

import pytest

from src.config.scoring import (
    DEFAULT_CONFIG,
    ScoringConfig,
)


def test_default_config_exists():
    """DEFAULT_CONFIG should be available."""
    assert DEFAULT_CONFIG is not None
    assert isinstance(DEFAULT_CONFIG, ScoringConfig)


def test_overall_weights_are_positive():
    """All overall weights should be positive (normalized at runtime)."""
    w = DEFAULT_CONFIG.weights
    assert w.dog > 0
    assert w.commute > 0
    assert w.quiet > 0
    assert w.aesthetics > 0
    assert w.value > 0
    assert w.size > 0
    assert w.demographics > 0


def test_commute_weights_sum_to_one():
    """Commute destination weights should sum to 1.0."""
    c = DEFAULT_CONFIG.commute
    total = c.weight_work + c.weight_oakdale + c.weight_alex
    assert total == pytest.approx(1.0)


def test_config_is_immutable():
    """Config should be frozen (immutable)."""
    with pytest.raises(AttributeError):
        DEFAULT_CONFIG.weights.dog = 0.5  # type: ignore[misc]
