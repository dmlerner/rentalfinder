"""Raw data models for external API responses.

These dataclasses capture the structure of raw data from Apify, HowLoud, etc.
before normalization. They provide type safety at the API boundary.
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ApifyListingRaw:
    """Raw listing data from Apify Zillow scraper.

    This is the first typed representation of scraped data.
    All fields are optional except zpid (Zillow's unique ID).
    """

    zpid: str
    street_address: str | None = None
    city: str | None = None
    state: str | None = None
    zip_code: str | None = None
    price: int | None = None
    bedrooms: int | None = None
    bathrooms: float | None = None
    sqft: int | None = None
    latitude: float | None = None
    longitude: float | None = None
    description: str | None = None
    detail_url: str | None = None
    image_urls: tuple[str, ...] = ()

    @classmethod
    def from_zillow(cls, raw: dict[str, Any]) -> "ApifyListingRaw":
        """Parse raw Zillow API response into typed dataclass."""
        # Handle nested address
        address = raw.get("address", {})
        if isinstance(address, dict):
            street = address.get("streetAddress")
            city = address.get("city")
            state = address.get("state")
            zip_code = address.get("zipcode")
        else:
            # Address might be a string
            street = str(address) if address else None
            city = raw.get("city")
            state = raw.get("state")
            zip_code = raw.get("zipcode")

        # Extract photos
        photos = raw.get("photos", []) or raw.get("galleryPhotos", []) or []
        image_urls: list[str] = []
        for p in photos:
            if isinstance(p, str):
                image_urls.append(p)
            elif isinstance(p, dict) and "url" in p:
                image_urls.append(p["url"])

        # Fallback to single image
        if not image_urls:
            img = raw.get("imgSrc") or raw.get("desktopWebHdpImageLink")
            if img:
                image_urls = [img]

        return cls(
            zpid=str(raw.get("zpid", "")),
            street_address=street,
            city=city,
            state=state,
            zip_code=zip_code,
            price=raw.get("price") if isinstance(raw.get("price"), int) else None,
            bedrooms=raw.get("bedrooms"),
            bathrooms=raw.get("bathrooms"),
            sqft=raw.get("livingArea"),
            latitude=raw.get("latitude"),
            longitude=raw.get("longitude"),
            description=raw.get("description"),
            detail_url=raw.get("detailUrl"),
            image_urls=tuple(image_urls),
        )


@dataclass(frozen=True, slots=True)
class HowLoudResponse:
    """Parsed response from HowLoud noise API.

    HowLoud returns a noise score (0-100) and descriptive level.
    Higher scores = noisier locations.
    """

    score: int | None = None
    level: str | None = None
    traffic_score: int | None = None

    @classmethod
    def from_api(cls, raw: dict[str, Any]) -> "HowLoudResponse":
        """Parse HowLoud API response."""
        result = raw.get("result", [])
        if not result or not isinstance(result, list):
            return cls()

        first = result[0] if result else {}
        return cls(
            score=first.get("score"),
            level=first.get("scoretext"),
            traffic_score=raw.get("trafficScore"),
        )


@dataclass(frozen=True, slots=True)
class ClaudeAnalysisResponse:
    """Parsed response from Claude listing analysis.

    Claude returns structured JSON with dog suitability, aesthetics,
    value assessment, and scam detection.
    """

    dog_score: int | None = None
    dog_notes: str | None = None
    aesthetics: int | None = None
    value_score: int | None = None
    is_scam: bool = False
    scam_reason: str | None = None

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> "ClaudeAnalysisResponse":
        """Parse Claude's JSON response."""
        return cls(
            dog_score=raw.get("dog_score"),
            dog_notes=raw.get("dog_notes"),
            aesthetics=raw.get("aesthetics"),
            value_score=raw.get("value_score"),
            is_scam=raw.get("is_scam", False),
            scam_reason=raw.get("scam_reason"),
        )
