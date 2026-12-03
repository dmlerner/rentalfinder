"""Tests for per-user commute destinations."""

from src.user_config import load_user_config


def test_dana_has_commute_destinations():
    """Dana's config should have commute_destinations list."""
    config = load_user_config("dana")
    assert hasattr(config, "commute_destinations")
    assert isinstance(config.commute_destinations, list)
    assert len(config.commute_destinations) >= 1

    # Each destination has name, address, weight
    dest = config.commute_destinations[0]
    assert "name" in dest
    assert "address" in dest
    assert "weight" in dest
    assert isinstance(dest["weight"], (int, float))


def test_commute_destinations_weights_sum_to_one():
    """Commute destination weights should sum to approximately 1.0."""
    config = load_user_config("dana")
    total = sum(d["weight"] for d in config.commute_destinations)
    assert 0.99 <= total <= 1.01, f"Weights sum to {total}, expected ~1.0"


def test_alex_has_work_commute():
    """Alex's config should have work as commute destination."""
    config = load_user_config("alex")
    assert len(config.commute_destinations) >= 1

    names = [d["name"] for d in config.commute_destinations]
    assert "work" in names

    # Should have an address containing "Midtown" or "San Diego"
    addresses = " ".join(d["address"] for d in config.commute_destinations)
    assert "Midtown" in addresses or "San Diego" in addresses
