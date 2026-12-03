# src/claude_invoker.py
"""Invoke Claude Code CLI for image analysis and email composition.

All AI invocations go through a claudepool PooledBackend.
"""

import json
import logging
import re
from typing import Any

from claudepool import PooledBackend

logger = logging.getLogger(__name__)


class ClaudeInvoker:
    def __init__(self, backend: PooledBackend, timeout_seconds: int = 300, custom_prompts: dict[str, str] | None = None):
        self.backend = backend
        self.timeout_seconds = timeout_seconds
        self.custom_prompts = custom_prompts or {}

    def update_prompts(self, prompts: dict[str, str]):
        """Update custom prompts (for config refresh during long runs)."""
        self.custom_prompts = prompts

    def _get_dog_instructions(self) -> str:
        """Get dog analysis instructions from custom prompts or default."""
        custom = self.custom_prompts.get("dog_prompt", "")
        if custom:
            return f"\n\nUSER INSTRUCTIONS FOR DOG ANALYSIS:\n{custom}\n"
        return ""

    def _get_aesthetics_instructions(self) -> str:
        """Get aesthetics instructions from custom prompts or default."""
        custom = self.custom_prompts.get("aesthetics_prompt", "")
        if custom:
            return f"\n\nUSER INSTRUCTIONS FOR AESTHETICS:\n{custom}\n"
        return ""

    def _get_scam_instructions(self) -> str:
        """Get scam detection instructions from custom prompts or default."""
        custom = self.custom_prompts.get("scam_prompt", "")
        if custom:
            return f"\n\nUSER INSTRUCTIONS FOR SCAM DETECTION:\n{custom}\n"
        return ""

    def _build_image_prompt(self, listing: dict[str, Any], image_paths: list[str]) -> str:
        """Build the prompt for image-based listing analysis."""
        image_list = "\n".join([f"- {p}" for p in image_paths])

        price = listing.get("price", "N/A")
        sqft = listing.get("sqft", "N/A")
        city = listing.get("city", "N/A")
        description = (listing.get("description") or "N/A")[:1500]

        listing_mode = listing.get("listing_mode", "rent")
        is_buy = listing_mode == "buy"

        if is_buy:
            opening = "Analyze this property listing FOR SALE (purchase, NOT rental)."
            price_str = f"${price:,}" if isinstance(price, (int, float)) else f"${price}"
            price_line = f"- Asking Price: {price_str} (one-time purchase price, NOT monthly rent)"
            value_q = f"3. VALUE: Is {price_str} a fair purchase price for what you see in {city}?"
            utility_q = "5. HOA/FEES: What HOA fees or assessments are mentioned?"
            scam_q = "4. SCAM CHECK: Any red flags? NOTE: This is a FOR-SALE listing. The price is a one-time purchase price, NOT monthly rent. Do NOT flag as scam just because the price seems high for rent — it is a purchase price."
        else:
            opening = "Analyze this rental listing for a person with a large active dog who needs outdoor space."
            price_line = f"- Price: ${price}/month"
            value_q = f"3. VALUE: Is ${price}/mo fair for what you see in {city}? Does quality match price?"
            utility_q = "5. UTILITIES: Which utilities are INCLUDED in rent (not paid by tenant)?"
            scam_q = "4. SCAM CHECK: Any red flags (too good to be true, stock photos, inconsistencies)?"

        return f"""{opening}

LISTING:
- Title: {listing.get("title", "N/A")}
- Address: {listing.get("address", "N/A")}
- City: {city}
{price_line}
- Square Feet: {sqft}
- Description: {description}

IMAGES TO ANALYZE (use Read tool to view each):
{image_list}

Look at ALL images and analyze:
1. DOG SUITABILITY: Is there a yard? Fenced? How big? Could a large active dog run/play here?
2. AESTHETICS: Visual quality, condition, style, natural light, finishes
{value_q}
{scam_q}
{utility_q}
{self._get_dog_instructions()}{self._get_aesthetics_instructions()}{self._get_scam_instructions()}
Score DOG (1-100): 90-100=fenced acreage/ranch, 80-89=large fenced yard, 70-79=medium fenced yard, 60-69=small fenced yard, 50-59=tiny yard or unfenced+trails, 40-49=patio+nearby parks, 30-39=balcony+park by car, 20-29=no outdoor, 10-19=upper floor apt, 1-9=no pets policy
Score AESTHETICS (1-100): 90-100=stunning/magazine-quality, 80-89=beautiful, 70-79=very nice, 60-69=nice, 50-59=average, 40-49=dated, 30-39=poor condition, 20-29=bad, 1-19=serious issues
Score VALUE (1-100): 90-100=incredible deal, 70-89=good value, 50-69=fair, 30-49=overpriced, 1-29=way overpriced

Use the FULL 1-100 range. Don't cluster at round numbers.

Respond with ONLY this JSON (no other text):
{{
  "dog_score": <1-100>,
  "dog_notes": "<brief explanation of outdoor space>",
  "aesthetics": <1-100>,
  "value_score": <1-100>,
  "is_scam": <true/false>,
  "scam_reason": "<if scam, why>",
  "utilities": {{
    "water": <true if included, false if tenant pays, null if unknown>,
    "trash": <true/false/null>,
    "gas": <true/false/null>,
    "electric": <true/false/null>,
    "sewer": <true/false/null>,
    "internet": <true/false/null>
  }}
}}"""

    def _build_description_prompt(self, listing: dict[str, Any]) -> str:
        """Build the prompt for description-only listing analysis."""
        price = listing.get("price", "N/A")
        sqft = listing.get("sqft", "N/A")
        city = listing.get("city", "N/A")
        description = (listing.get("description") or "N/A")[:1500]

        listing_mode = listing.get("listing_mode", "rent")
        is_buy = listing_mode == "buy"

        if is_buy:
            opening = "Analyze this property listing FOR SALE (purchase, NOT rental)."
            price_str = f"${price:,}" if isinstance(price, (int, float)) else f"${price}"
            price_line = f"- Asking Price: {price_str} (one-time purchase price, NOT monthly rent)"
            value_q = f"2. VALUE: Is {price_str} a fair purchase price for the area and description in {city}?"
            utility_q = "4. HOA/FEES: What HOA fees or assessments are mentioned?"
            scam_q = "3. SCAM CHECK: Any red flags? NOTE: This is a FOR-SALE listing. The price is a one-time purchase price, NOT monthly rent. Do NOT flag as scam just because the price seems high for rent — it is a purchase price."
        else:
            opening = "Analyze this rental listing for a person with a large active dog who needs outdoor space."
            price_line = f"- Price: ${price}/month"
            value_q = f"2. VALUE: Is ${price}/mo fair for the area and description in {city}?"
            utility_q = "4. Which utilities are INCLUDED in rent (not paid by tenant)?"
            scam_q = "3. Scam likelihood (too good to be true, weird language, etc.)"

        return f"""{opening}

LISTING:
- Title: {listing.get("title", "N/A")}
- Address: {listing.get("address", "N/A")}
- City: {city}
{price_line}
- Square Feet: {sqft}
- Description: {description}

Based on the text ONLY, estimate:
1. Dog suitability (yard mentions, pet policy, property type)
2. AESTHETICS: Based on description keywords, infer quality (renovated/modern=high, dated/worn=low)
{value_q}
{scam_q}
{utility_q}
{self._get_dog_instructions()}{self._get_aesthetics_instructions()}{self._get_scam_instructions()}
Score DOG (1-100): 90-100=fenced acreage/ranch, 80-89=large fenced yard, 70-79=medium fenced yard, 60-69=small fenced yard, 50-59=tiny yard or unfenced+trails, 40-49=patio+nearby parks, 30-39=balcony+park by car, 20-29=no outdoor, 10-19=upper floor apt, 1-9=no pets policy
Score AESTHETICS (1-100): 90-100=stunning/magazine-quality, 80-89=beautiful, 70-79=very nice, 60-69=nice, 50-59=average, 40-49=dated, 30-39=poor condition, 20-29=bad, 1-19=serious issues
Score VALUE (1-100): 90-100=incredible deal, 70-89=good value, 50-69=fair, 30-49=overpriced, 1-29=way overpriced

Use the FULL 1-100 range. Don't cluster at round numbers.

Respond with ONLY this JSON:
{{
  "dog_score": <1-100>,
  "dog_notes": "<brief explanation>",
  "aesthetics": <1-100>,
  "value_score": <1-100>,
  "is_scam": <true/false>,
  "scam_reason": "<if scam, why>",
  "utilities": {{
    "water": <true if included, false if tenant pays, null if unknown>,
    "trash": <true/false/null>,
    "gas": <true/false/null>,
    "electric": <true/false/null>,
    "sewer": <true/false/null>,
    "internet": <true/false/null>
  }}
}}"""

    def analyze_listing_images(
        self, listing: dict[str, Any], image_paths: list[str]
    ) -> dict[str, Any] | None:
        """
        Invoke Claude Code to analyze a listing with images for dog suitability.

        Args:
            listing: Dict with title, description, address, price, etc.
            image_paths: List of local file paths to images

        Returns:
            Dict with dog_score (1-100), dog_notes, aesthetics (1-100), is_scam (bool)
        """
        # Fall back to description-only if no images provided
        if not image_paths:
            logger.warning(
                "No image paths provided, falling back to description-only analysis"
            )
            return self.analyze_description_only(listing)

        prompt = self._build_image_prompt(listing, image_paths)
        return self._query_and_parse(prompt, timeout=self.timeout_seconds)

    def analyze_description_only(
        self, listing: dict[str, Any]
    ) -> dict[str, Any] | None:
        """
        Analyze listing description without images (faster, for listings without photos).
        """
        prompt = self._build_description_prompt(listing)
        return self._query_and_parse(prompt, timeout=60)

    def compose_email(self, prompt: str) -> str | None:
        """
        Invoke Claude to compose an email.
        Returns the email text or None on failure.
        """
        try:
            result = self.backend.query(prompt, timeout=self.timeout_seconds, max_retries=0)
            return result.strip()
        except Exception as e:
            logger.error(f"Error invoking Claude: {e}")
            return None

    def query(self, prompt: str, timeout: int | None = None) -> str | None:
        """
        Generic text query. Returns raw text or None on failure.
        """
        try:
            result = self.backend.query(prompt, timeout=timeout or self.timeout_seconds, max_retries=0)
            return result
        except Exception as e:
            logger.error(f"Error invoking Claude: {e}")
            return None

    def _query_and_parse(self, prompt: str, timeout: int) -> dict[str, Any] | None:
        """Send a query and parse the JSON response. Returns None on any error."""
        try:
            result = self.backend.query(prompt, timeout=timeout, max_retries=0)
            return self._extract_json(result)
        except Exception as e:
            logger.error(f"Error invoking Claude: {e}")
            return None

    def _extract_json(self, text: str) -> dict[str, Any] | None:
        """Extract JSON from Claude's response (may be in code block)."""
        # Try to find JSON in code block
        json_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except json.JSONDecodeError:
                pass

        # Try to find raw JSON object
        json_match = re.search(r'\{[^{}]*"dog_score"[^{}]*\}', text, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group(0))
            except json.JSONDecodeError:
                pass

        # Try parsing the whole thing
        try:
            return json.loads(text.strip())
        except json.JSONDecodeError:
            logger.warning(f"Could not extract JSON from response: {text[:200]}...")
            return None
