"""Tests for Claude-powered zip code discovery."""

import json
from unittest.mock import patch

import pytest

from src.pipeline.zip_discovery import discover_zip_codes, build_discovery_prompt


def test_build_discovery_prompt_includes_description():
    """Prompt includes user description and budget."""
    prompt = build_discovery_prompt(
        description="Remote worker, wants quiet near social life in SD",
        listing_mode="rent",
        budget_max=2000,
        commute_destinations=[{"name": "midtown", "address": "Midtown, San Diego, CA"}],
        search_areas=["La Mesa", "Vista"],
    )
    assert "Remote worker" in prompt
    assert "2,000" in prompt
    assert "Midtown" in prompt
    assert "rent" in prompt


def test_build_discovery_prompt_buy_mode():
    """Prompt adjusts for buy mode."""
    prompt = build_discovery_prompt(
        description="Looking for affordable condo near Midtown",
        listing_mode="buy",
        budget_max=800000,
        commute_destinations=[],
        search_areas=["San Diego"],
    )
    assert "buy" in prompt.lower() or "purchase" in prompt.lower()
    assert "800,000" in prompt


def test_discover_zip_codes_parses_response():
    """discover_zip_codes extracts zip codes from Claude response."""
    fake_response = json.dumps({
        "zip_codes": [
            {"zip": "92104", "area": "Midtown", "reasoning": "Walkable, social"},
            {"zip": "91941", "area": "La Mesa", "reasoning": "Affordable, quiet"},
        ],
        "summary": "Focused on central SD neighborhoods..."
    })

    with patch("src.pipeline.zip_discovery._call_claude_for_zips", return_value=fake_response):
        result = discover_zip_codes(
            description="Wants quiet near social life",
            listing_mode="rent",
            budget_max=2000,
            commute_destinations=[],
            search_areas=[],
        )
        assert result["zip_codes"] == ["92104", "91941"]
        assert len(result["details"]) == 2
        assert result["details"][0]["area"] == "Midtown"


def test_discover_zip_codes_handles_malformed_response():
    """Gracefully handles non-JSON Claude response."""
    with patch("src.pipeline.zip_discovery._call_claude_for_zips",
               return_value="Here are some zip codes: 92104, 91941"):
        result = discover_zip_codes(
            description="test",
            listing_mode="rent",
            budget_max=2000,
            commute_destinations=[],
            search_areas=[],
        )
        assert "92104" in result["zip_codes"]
        assert "91941" in result["zip_codes"]


def test_discover_zip_codes_parses_json_in_markdown():
    """Extracts JSON from markdown code block."""
    response = '''Here's my analysis:

```json
{
  "zip_codes": [
    {"zip": "92104", "area": "Midtown", "reasoning": "Social hub"},
    {"zip": "92116", "area": "University Heights", "reasoning": "Walkable"}
  ],
  "summary": "Central neighborhoods"
}
```

These areas are great!'''

    with patch("src.pipeline.zip_discovery._call_claude_for_zips", return_value=response):
        result = discover_zip_codes(
            description="test", listing_mode="rent", budget_max=2000,
            commute_destinations=[], search_areas=[],
        )
        assert result["zip_codes"] == ["92104", "92116"]
        assert result["summary"] == "Central neighborhoods"
