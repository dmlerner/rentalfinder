# tests/unit/test_claude_invoker_buy.py
"""Tests that Claude invoker generates correct prompts for buy mode."""

from unittest.mock import MagicMock

from src.claude_invoker import ClaudeInvoker


def test_buy_mode_prompt_no_monthly():
    """Buy mode prompt should NOT say '/month' or 'rental listing'."""
    backend = MagicMock()
    backend.query.return_value = '{"dog_score": 30, "dog_notes": "no yard", "aesthetics": 70, "value_score": 65, "is_scam": false, "scam_reason": "", "utilities": {}}'
    invoker = ClaudeInvoker(backend=backend)
    listing = {
        "title": "Condo in Downtown SD",
        "address": "123 Main St",
        "city": "San Diego",
        "price": 650000,
        "sqft": 1200,
        "description": "Beautiful 2BR condo",
        "listing_mode": "buy",
    }

    invoker.analyze_description_only(listing)

    prompt = backend.query.call_args[0][0]
    assert "/month" not in prompt, f"Buy prompt should not say /month"
    assert "rental listing" not in prompt.lower(), f"Buy prompt should not say 'rental listing'"
    assert "purchase" in prompt.lower() or "sale" in prompt.lower() or "buy" in prompt.lower() or "asking price" in prompt.lower()


def test_rent_mode_prompt_has_monthly():
    """Rent mode prompt should say '/month'."""
    backend = MagicMock()
    backend.query.return_value = '{"dog_score": 50, "dog_notes": "small yard", "aesthetics": 60, "value_score": 70, "is_scam": false, "scam_reason": "", "utilities": {}}'
    invoker = ClaudeInvoker(backend=backend)
    listing = {
        "title": "Apt in Oakdale",
        "address": "456 Oak Ave",
        "city": "Oakdale",
        "price": 1800,
        "sqft": 900,
        "description": "Nice 2BR apartment",
        "listing_mode": "rent",
    }

    invoker.analyze_description_only(listing)

    prompt = backend.query.call_args[0][0]
    assert "/month" in prompt or "/mo" in prompt


def test_buy_mode_image_prompt_no_monthly():
    """Buy mode image analysis prompt should NOT say '/month'."""
    backend = MagicMock()
    backend.query.return_value = '{"dog_score": 60, "dog_notes": "has yard", "aesthetics": 75, "value_score": 70, "is_scam": false, "scam_reason": "", "utilities": {}}'
    invoker = ClaudeInvoker(backend=backend)
    listing = {
        "title": "House",
        "address": "789 Elm Dr",
        "city": "San Diego",
        "price": 750000,
        "sqft": 1500,
        "description": "3BR house",
        "listing_mode": "buy",
    }

    invoker.analyze_listing_images(listing, ["/tmp/test.jpg"])

    prompt = backend.query.call_args[0][0]
    assert "/month" not in prompt
    assert "rental listing" not in prompt.lower()
    assert "asking price" in prompt.lower() or "purchase" in prompt.lower() or "for sale" in prompt.lower()


def test_default_listing_mode_is_rent():
    """Missing listing_mode should default to rent behavior."""
    backend = MagicMock()
    backend.query.return_value = '{"dog_score": 40, "dog_notes": "no yard", "aesthetics": 50, "value_score": 60, "is_scam": false, "scam_reason": "", "utilities": {}}'
    invoker = ClaudeInvoker(backend=backend)
    listing = {
        "title": "Apartment",
        "address": "100 First St",
        "city": "Oakdale",
        "price": 1500,
        "sqft": 800,
        "description": "Nice place",
        # no listing_mode key
    }

    invoker.analyze_description_only(listing)

    prompt = backend.query.call_args[0][0]
    assert "/month" in prompt or "/mo" in prompt


def test_buy_mode_has_hoa_question():
    """Buy mode prompt should ask about HOA/fees, not utilities included in rent."""
    backend = MagicMock()
    backend.query.return_value = '{"dog_score": 30, "dog_notes": "no yard", "aesthetics": 60, "value_score": 55, "is_scam": false, "scam_reason": "", "utilities": {}}'
    invoker = ClaudeInvoker(backend=backend)
    listing = {
        "title": "Condo",
        "address": "200 Second St",
        "city": "San Diego",
        "price": 500000,
        "sqft": 1000,
        "description": "Nice condo",
        "listing_mode": "buy",
    }

    invoker.analyze_description_only(listing)

    prompt = backend.query.call_args[0][0]
    assert "hoa" in prompt.lower() or "fees" in prompt.lower()
    assert "included in rent" not in prompt.lower()


def test_buy_mode_price_formatting():
    """Buy mode should format price with commas, not /month."""
    backend = MagicMock()
    backend.query.return_value = '{"dog_score": 70, "dog_notes": "nice yard", "aesthetics": 65, "value_score": 60, "is_scam": false, "scam_reason": "", "utilities": {}}'
    invoker = ClaudeInvoker(backend=backend)
    listing = {
        "title": "House",
        "address": "300 Third St",
        "city": "Oakdale",
        "price": 649000,
        "sqft": 1400,
        "description": "3BR house with yard",
        "listing_mode": "buy",
    }

    invoker.analyze_description_only(listing)

    prompt = backend.query.call_args[0][0]
    assert "649,000" in prompt, f"Buy mode should format price with commas"
    assert "/month" not in prompt


def test_buy_mode_scam_check_says_purchase():
    """Buy mode scam check should explicitly say it's a purchase, not rental."""
    backend = MagicMock()
    backend.query.return_value = '{"dog_score": 20, "dog_notes": "no yard", "aesthetics": 55, "value_score": 60, "is_scam": false, "scam_reason": "", "utilities": {}}'
    invoker = ClaudeInvoker(backend=backend)
    listing = {
        "title": "Condo",
        "address": "400 Fourth St",
        "city": "San Diego",
        "price": 525000,
        "sqft": 900,
        "description": "Studio condo",
        "listing_mode": "buy",
    }

    invoker.analyze_description_only(listing)

    prompt = backend.query.call_args[0][0]
    assert "purchase price" in prompt.lower(), "Scam check should mention purchase price"
    assert "not monthly rent" in prompt.lower() or "not rent" in prompt.lower(), "Scam check should clarify not rent"
