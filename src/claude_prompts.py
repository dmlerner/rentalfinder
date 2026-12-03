# src/claude_prompts.py
"""Prompt templates for Claude analysis."""

from pathlib import Path
from typing import Any

PROMPTS_DIR = Path(__file__).parent.parent / "prompts"


def load_prompt(name: str) -> str:
    """Load a prompt template from the prompts directory."""
    path = PROMPTS_DIR / f"{name}.md"
    return path.read_text()


def render_listing_analysis_prompt(listing: dict[str, Any], image_count: int) -> str:
    """Render the listing analysis prompt with listing data."""
    template = load_prompt("analyze_listing")

    replacements = {
        "{{address}}": listing.get("address", "Unknown"),
        "{{city}}": listing.get("city", "Unknown"),
        "{{price}}": str(listing.get("price", "Unknown")),
        "{{beds}}": str(listing.get("beds", "?")),
        "{{baths}}": str(listing.get("baths", "?")),
        "{{sqft}}": str(listing.get("sqft", "?")),
        "{{noise_score}}": str(listing.get("noise_score", "?")),
        "{{commute_work}}": str(listing.get("commute_work", "?")),
        "{{commute_oakdale}}": str(listing.get("commute_oakdale", "?")),
        "{{commute_pine_hills}}": str(listing.get("commute_pine_hills", "?")),
        "{{description}}": listing.get("description", "No description available"),
        "{{image_count}}": str(image_count),
    }

    result = template
    for key, value in replacements.items():
        result = result.replace(key, value)

    return result


def render_email_prompt(
    top_picks: list[dict], total_listings: int, sheet_url: str
) -> str:
    """Render the email composition prompt."""
    return f"""Write a friendly email to Dana about this week's apartment recommendations.

Dana is looking for a place for herself and her large active dog. The dog's needs are paramount - she needs outdoor space.

## Top Picks This Week

{_format_picks_for_prompt(top_picks)}

## Context
- Total listings in spreadsheet: {total_listings}
- Full spreadsheet: {sheet_url}
- If no great options this week, be honest but encouraging

## Email Requirements
- Warm, friendly tone (you're helping a friend)
- Lead with the best option if there's a clear winner
- Mention the dog suitability for each pick
- Keep it scannable - she's busy
- End with link to full spreadsheet
- Sign off as "Your Apartment-Finding Robot"

Write the email body only (no subject line, that's handled separately).
"""


def _format_picks_for_prompt(picks: list[dict]) -> str:
    """Format top picks for the email prompt."""
    if not picks:
        return "No standout listings this week."

    lines = []
    for i, pick in enumerate(picks, 1):
        # Support both old and new column names
        price = pick.get("$", pick.get("Price", pick.get("price", "?")))
        beds = pick.get("Bed", pick.get("Beds", pick.get("beds", "?")))
        baths = pick.get("Bath", pick.get("Baths", pick.get("baths", "?")))
        dog_score = pick.get("Dog", pick.get("Dog Score", pick.get("dog_score", "?")))
        dog_notes = pick.get("Notes", pick.get("Dog Notes", pick.get("dog_notes", "")))
        aesthetics = pick.get(
            "Look", pick.get("Aesthetics", pick.get("aesthetics", "?"))
        )
        commute_work = pick.get(
            "Work", pick.get("Commute Work", pick.get("commute_work", "?"))
        )

        lines.append(f"""
### Pick {i}: {pick.get("Address", pick.get("address", "Unknown"))}
- Price: ${price}/month
- Beds/Baths: {beds}/{baths}
- Dog Score: {dog_score}/100 - {dog_notes}
- Aesthetics: {aesthetics}/100
- Commute to work: {commute_work} min
- URL: {pick.get("URL", pick.get("url", ""))}
""")
    return "\n".join(lines)
