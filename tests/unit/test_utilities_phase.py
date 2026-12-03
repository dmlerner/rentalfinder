"""Unit tests for utilities phase."""

from unittest.mock import MagicMock


class TestUtilitiesFallback:
    """Tests for _fallback_results returning None instead of False."""

    def test_fallback_returns_none_not_false(self):
        """Fallback should return None values so listings can be retried."""
        from src.pipeline.utilities_phase import _fallback_results

        listings = [{"id": "test_1"}, {"id": "test_2"}]
        results = _fallback_results(listings)

        assert len(results) == 2
        for r in results:
            assert r["water"] is None
            assert r["trash"] is None
            assert r["gas"] is None
            assert r["electric"] is None
            assert r["sewer"] is None
            assert r["internet"] is None


def test_extract_utilities_batch_uses_invoker():
    """extract_utilities_batch should call invoker.query() and parse results."""
    from src.pipeline.utilities_phase import extract_utilities_batch

    invoker = MagicMock()
    invoker.query.return_value = '[{"id": "1", "water": true, "trash": true, "gas": false, "electric": false, "sewer": false, "internet": false}]'
    listings = [{"id": "1", "address": "123 Main", "desc": "Water and trash included"}]
    results = extract_utilities_batch(listings, invoker=invoker)
    invoker.query.assert_called_once()
    assert results[0]["water"] is True
    assert results[0]["trash"] is True
    assert results[0]["gas"] is False


def test_extract_utilities_batch_returns_fallback_on_error():
    """When invoker.query() returns None, fallback results should be returned."""
    from src.pipeline.utilities_phase import extract_utilities_batch

    invoker = MagicMock()
    invoker.query.return_value = None  # query returns None on error
    listings = [{"id": "1", "address": "123 Main", "desc": "test"}]
    results = extract_utilities_batch(listings, invoker=invoker)
    assert results[0]["water"] is None  # fallback returns None values
    assert results[0]["trash"] is None
    assert results[0]["id"] == "1"


def test_extract_utilities_batch_empty_listings():
    """Empty listings list should return empty list without calling invoker."""
    from src.pipeline.utilities_phase import extract_utilities_batch

    invoker = MagicMock()
    results = extract_utilities_batch([], invoker=invoker)
    assert results == []
    invoker.query.assert_not_called()
