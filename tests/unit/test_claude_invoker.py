# tests/unit/test_claude_invoker.py
from unittest.mock import MagicMock


def test_claude_invoker_parses_json_response():
    from src.claude_invoker import ClaudeInvoker

    backend = MagicMock()
    backend.query.return_value = '{"dog_score": 4, "dog_notes": "yard", "aesthetics": 3, "value_score": 50, "is_scam": false, "scam_reason": null, "utilities": {}}'
    invoker = ClaudeInvoker(backend=backend)
    result = invoker.analyze_listing_images(
        {"title": "Test", "address": "123 Main", "price": 1500, "sqft": 600, "description": "Nice"},
        ["/path/to/img.jpg"],
    )
    assert result is not None
    assert result["dog_score"] == 4
    assert result["aesthetics"] == 3
    backend.query.assert_called_once()


def test_claude_invoker_handles_timeout():
    from src.claude_invoker import ClaudeInvoker
    from claudepool.exceptions import QueryTimeoutError

    backend = MagicMock()
    backend.query.side_effect = QueryTimeoutError("timeout")
    invoker = ClaudeInvoker(backend=backend)
    result = invoker.analyze_listing_images(
        {"title": "Test", "address": "123 Main", "price": 1500, "description": "Nice"},
        ["/path/to/img.jpg"],
    )
    assert result is None


def test_claude_invoker_handles_raw_json():
    from src.claude_invoker import ClaudeInvoker

    backend = MagicMock()
    backend.query.return_value = '{"dog_score": 5, "aesthetics": 4, "is_scam": false}'
    invoker = ClaudeInvoker(backend=backend)
    result = invoker.analyze_description_only(
        {"title": "Test", "address": "123 Main", "price": 1500, "description": "Nice"},
    )
    assert result is not None
    assert result["dog_score"] == 5


def test_claude_invoker_compose_email():
    from src.claude_invoker import ClaudeInvoker

    backend = MagicMock()
    backend.query.return_value = "Hi Dana!\n\nHere are your picks..."
    invoker = ClaudeInvoker(backend=backend)
    result = invoker.compose_email("test prompt")
    assert result is not None
    assert "Hi Dana" in result


def test_analyze_listing_images_requests_value_score():
    from src.claude_invoker import ClaudeInvoker

    backend = MagicMock()
    backend.query.return_value = '{"dog_score": 4, "dog_notes": "yard", "aesthetics": 4, "value_score": 4, "is_scam": false}'
    invoker = ClaudeInvoker(backend=backend)
    result = invoker.analyze_listing_images(
        {"title": "Test", "address": "123 Main", "price": 1500, "sqft": 600, "description": "Nice"},
        ["/img1.jpg", "/img2.jpg"],
    )
    prompt = backend.query.call_args[0][0]
    assert "value_score" in prompt
    assert "600" in prompt
    assert result is not None
    assert result["value_score"] == 4


def test_analyze_listing_images_no_image_limit():
    from src.claude_invoker import ClaudeInvoker

    backend = MagicMock()
    backend.query.return_value = '{"dog_score": 4, "dog_notes": "yard", "aesthetics": 4, "value_score": 4, "is_scam": false}'
    invoker = ClaudeInvoker(backend=backend)
    images = [f"/img{i}.jpg" for i in range(20)]
    invoker.analyze_listing_images(
        {"title": "Test", "address": "123 Main", "price": 1500, "description": "Nice"},
        images,
    )
    prompt = backend.query.call_args[0][0]
    assert "/img19.jpg" in prompt


def test_query_method():
    """The generic query() method should return raw text."""
    from src.claude_invoker import ClaudeInvoker

    backend = MagicMock()
    backend.query.return_value = "some response"
    invoker = ClaudeInvoker(backend=backend)
    result = invoker.query("some prompt", timeout=60)
    assert result == "some response"
    backend.query.assert_called_once()


def test_query_method_returns_none_on_error():
    from src.claude_invoker import ClaudeInvoker

    backend = MagicMock()
    backend.query.side_effect = Exception("boom")
    invoker = ClaudeInvoker(backend=backend)
    result = invoker.query("some prompt")
    assert result is None
