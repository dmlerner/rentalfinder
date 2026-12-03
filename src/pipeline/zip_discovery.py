"""Claude-powered zip code discovery for user search areas.

Uses Claude with web search to convert a free-text description of what
a user is looking for into a curated list of zip codes for Zillow scraping.
"""

import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


def build_discovery_prompt(
    description: str,
    listing_mode: str,
    budget_max: int,
    commute_destinations: list[dict],
    search_areas: list[str],
) -> str:
    """Build the prompt for Claude zip code discovery."""
    mode_label = "renting" if listing_mode == "rent" else "buying"

    commute_section = ""
    if commute_destinations:
        destinations = "\n".join(
            f"  - {d['name']}: {d.get('address', 'N/A')} (weight: {d.get('weight', 'N/A')})"
            for d in commute_destinations
        )
        commute_section = f"\nCommute destinations (and relative importance):\n{destinations}"

    existing_areas = ""
    if search_areas:
        existing_areas = f"\nCurrently configured search areas: {', '.join(search_areas)}"

    return f"""You are helping someone find a place to live in the San Diego, California area.

**Their situation:**
{description}

**Key facts:**
- Mode: {mode_label}
- Budget: ${budget_max:,}/{'month' if listing_mode == 'rent' else 'total'}
{commute_section}
{existing_areas}

**Your task:**
Research San Diego area zip codes and return a curated list of zip codes to search on Zillow. Consider:
1. Which neighborhoods/areas match their description and lifestyle preferences
2. Which zip codes are realistically within their budget for {mode_label}
3. Proximity to their commute destinations (if any)
4. Include some aspirational areas IF listings within budget occasionally appear there
5. Don't include areas that are clearly outside their stated preferences

Use web search to verify current rental/purchase prices in San Diego neighborhoods.

**Return your answer as JSON** with this exact format:
```json
{{
  "zip_codes": [
    {{"zip": "92104", "area": "Midtown", "reasoning": "One sentence why"}},
    {{"zip": "91941", "area": "La Mesa", "reasoning": "One sentence why"}}
  ],
  "summary": "2-3 sentence summary of your reasoning"
}}
```

Return 10-20 zip codes. Prefer more over fewer -- it's better to cast a wide net
and filter later than to miss good listings.
"""


def _make_backend(max_workers: int = 1):
    """Create a claudepool backend for zip discovery."""
    from claudepool import PooledBackend, PoolMode

    return PooledBackend(
        min_workers=max_workers,
        max_workers=max_workers,
        mode=PoolMode.HERMETIC,
        worker_config={
            "max_turns": 20,
            "timeout": 300,
        },
    )


def _call_claude_for_zips(prompt: str, backend=None) -> str:
    """Call Claude via claudepool to discover zip codes.

    claudepool workers have full Claude Code capabilities including web search.

    Args:
        prompt: The discovery prompt
        backend: Optional shared PooledBackend. If None, creates a temporary one.
    """
    owns_backend = backend is None
    if owns_backend:
        backend = _make_backend(max_workers=1)
        backend.start()
    try:
        result = backend.query(prompt, timeout=300, max_retries=0)
        return result
    finally:
        if owns_backend:
            backend.stop()


def _parse_zip_response(response_text: str) -> dict[str, Any]:
    """Parse Claude's response into structured zip code data."""
    # Try to extract JSON block from markdown
    json_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", response_text, re.DOTALL)
    if json_match:
        try:
            data = json.loads(json_match.group(1))
            return {
                "zip_codes": [z["zip"] for z in data["zip_codes"]],
                "details": data["zip_codes"],
                "summary": data.get("summary", ""),
            }
        except (json.JSONDecodeError, KeyError):
            pass

    # Try plain JSON
    try:
        data = json.loads(response_text)
        return {
            "zip_codes": [z["zip"] for z in data["zip_codes"]],
            "details": data["zip_codes"],
            "summary": data.get("summary", ""),
        }
    except (json.JSONDecodeError, KeyError):
        pass

    # Regex fallback: extract 5-digit zip codes starting with 9 (SD area)
    zips = list(dict.fromkeys(re.findall(r"\b9\d{4}\b", response_text)))
    return {
        "zip_codes": zips,
        "details": [{"zip": z, "area": "unknown", "reasoning": "extracted from text"} for z in zips],
        "summary": "Parsed from unstructured response",
    }


def discover_zip_codes(
    description: str,
    listing_mode: str,
    budget_max: int,
    commute_destinations: list[dict],
    search_areas: list[str],
    backend=None,
) -> dict[str, Any]:
    """Discover zip codes for a user using Claude + web search.

    Args:
        description: Free-text description of what user is looking for
        listing_mode: "rent" or "buy"
        budget_max: Maximum budget
        commute_destinations: List of commute destination dicts
        search_areas: Currently configured search area city names
        backend: Optional shared claudepool backend for parallel execution

    Returns:
        Dict with keys:
          - zip_codes: list of zip code strings
          - details: list of dicts with zip, area, reasoning
          - summary: Claude's summary of reasoning
    """
    prompt = build_discovery_prompt(
        description=description,
        listing_mode=listing_mode,
        budget_max=budget_max,
        commute_destinations=commute_destinations,
        search_areas=search_areas,
    )

    logger.info(f"Discovering zip codes (budget=${budget_max:,}, mode={listing_mode})")
    response_text = _call_claude_for_zips(prompt, backend=backend)
    logger.info(f"Got Claude response ({len(response_text)} chars)")

    result = _parse_zip_response(response_text)
    logger.info(f"Discovered {len(result['zip_codes'])} zip codes: {result['zip_codes']}")

    return result


def discover_zip_codes_parallel(
    users: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Discover zip codes for multiple users in parallel on a shared pool.

    Args:
        users: List of dicts with keys: user_id, description, listing_mode,
               budget_max, commute_destinations, search_areas

    Returns:
        Dict mapping user_id to discovery result
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    backend = _make_backend(max_workers=len(users))
    backend.start()

    results = {}

    def _run(user):
        return user["user_id"], discover_zip_codes(
            description=user["description"],
            listing_mode=user["listing_mode"],
            budget_max=user["budget_max"],
            commute_destinations=user["commute_destinations"],
            search_areas=user["search_areas"],
            backend=backend,
        )

    try:
        with ThreadPoolExecutor(max_workers=len(users)) as executor:
            futures = {executor.submit(_run, u): u["user_id"] for u in users}
            for future in as_completed(futures):
                uid = futures[future]
                try:
                    user_id, result = future.result()
                    results[user_id] = result
                except Exception as e:
                    logger.error(f"Discovery failed for {uid}: {e}")
                    results[uid] = {"zip_codes": [], "details": [], "summary": f"Error: {e}"}
    finally:
        backend.stop()

    return results
