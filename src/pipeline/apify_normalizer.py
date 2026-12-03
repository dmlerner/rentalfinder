"""Normalize Apify scraper output to match database schema."""

import json
import re
from typing import Any

from src.models.raw_data import ApifyListingRaw

ZILLOW_BASE_URL = "https://www.zillow.com"


def _make_full_zillow_url(url: str | None) -> str | None:
    """Ensure Zillow URL is a full URL, not a relative path."""
    if not url:
        return None
    if url.startswith("/"):
        return f"{ZILLOW_BASE_URL}{url}"
    return url


def _parse_price(price_value: str | int | float | None) -> int | None:
    """Parse price from various formats to integer.

    Handles: "$2,500/mo", "$2500", 2500, "2500", "$1,850+/mo", etc.
    """
    if price_value is None:
        return None

    if isinstance(price_value, (int, float)):
        return int(price_value)

    if isinstance(price_value, str):
        # Remove currency symbols, commas, and trailing text like "/mo", "+", etc.
        cleaned = re.sub(r"[,$]", "", price_value)  # Remove $ and commas
        cleaned = re.sub(r"[+/].*$", "", cleaned)  # Remove +, /mo, etc.
        cleaned = cleaned.strip()

        # Try to extract a number
        match = re.search(r"(\d+)", cleaned)
        if match:
            return int(match.group(1))

    return None


def _parse_on_market_date(timestamp_ms: int | None) -> str | None:
    """Convert Zillow's onMarketDate timestamp (ms) to ISO date string."""
    if not timestamp_ms:
        return None
    try:
        from datetime import datetime

        # Zillow uses milliseconds since epoch
        dt = datetime.fromtimestamp(timestamp_ms / 1000)
        return dt.strftime("%Y-%m-%d")
    except (ValueError, OSError):
        return None


def _is_zillow_building_page(url: str | None) -> bool:
    """Check if URL is a building landing page (not an actual listing).

    Building pages like /apartments/city/building-name/ and /b/building-name/
    are marketing pages for entire buildings - they may have price ranges
    but not single unit prices. /homedetails/ URLs are actual unit listings.
    """
    if not url:
        return False
    # Building page patterns
    if "/apartments/" in url or "/b/" in url:
        return True
    return False


def _extract_photos(raw: dict[str, Any]) -> list[str]:
    """Extract image URLs from various Zillow photo formats.

    Zillow uses different fields: photos, galleryPhotos, responsivePhotos, originalPhotos.
    Also handles already-normalized data with image_urls as comma-separated string.

    Args:
        raw: Raw listing dict

    Returns:
        List of image URLs
    """
    # Check for already-normalized data (comma-separated image_urls string)
    existing_urls = raw.get("image_urls")
    if existing_urls and isinstance(existing_urls, str):
        return existing_urls.split(",")

    photos = (
        raw.get("photos", [])
        or raw.get("galleryPhotos", [])
        or raw.get("responsivePhotos", [])
        or raw.get("originalPhotos", [])
    )

    image_urls = []
    if isinstance(photos, list):
        for p in photos:
            if not p:
                continue
            if isinstance(p, str):
                image_urls.append(p)
            elif isinstance(p, dict):
                # Detailed format: {mixedSources: {jpeg: [{url: ...}]}}
                if "mixedSources" in p:
                    jpegs = p["mixedSources"].get("jpeg", [])
                    if jpegs:
                        # Get largest image (last in list)
                        image_urls.append(jpegs[-1].get("url", ""))
                elif "url" in p:
                    image_urls.append(p["url"])

    # Fallback to desktopWebHdpImageLink or imgSrc from search results
    if not image_urls:
        desktop_link = raw.get("desktopWebHdpImageLink")
        img_src = raw.get("imgSrc")
        if desktop_link and isinstance(desktop_link, str):
            image_urls = [desktop_link]
        elif img_src and isinstance(img_src, str):
            image_urls = [img_src]

    return image_urls


def _extract_contact_info(raw: dict[str, Any]) -> dict[str, str | None]:
    """Extract contact information from listing.

    Args:
        raw: Raw listing dict

    Returns:
        Dict with contact_phone, contact_name, contact_email
    """
    attribution = raw.get("attributionInfo", {}) or {}

    building_phone = raw.get("buildingPhoneNumber")
    agent_phone = attribution.get("agentPhoneNumber")
    broker_phone = attribution.get("brokerPhoneNumber")

    agent_name = attribution.get("agentName")
    broker_name = attribution.get("brokerName")
    agent_email = attribution.get("agentEmail")

    return {
        "contact_phone": building_phone or agent_phone or broker_phone,
        "contact_name": agent_name or broker_name,
        "contact_email": agent_email,
    }


def _detect_listing_mode(raw: dict[str, Any]) -> str:
    """Detect listing mode (rent / buy / sold) from raw Apify fields."""
    status_type = raw.get("statusType", "").upper()
    home_status = raw.get("homeStatus", "").upper()

    if "SOLD" in status_type or "SOLD" in home_status:
        return "sold"
    if "FOR_RENT" in status_type or "RENT" in home_status:
        return "rent"
    if "FOR_SALE" in status_type or "SALE" in home_status:
        return "buy"

    # Default to rent for backwards compatibility
    return "rent"


def _normalize_sold_date(value: Any) -> str | None:
    """Coerce a sold-date value into 'YYYY-MM-DD' format.

    Zillow's Apify scraper emits sold dates as epoch milliseconds (e.g.
    1776902400000) for some fields and as 'YYYY-MM-DD' strings for others.
    Normalize both to ISO date strings so the sheet renders cleanly.
    """
    if value is None or value == "":
        return None
    # Already an ISO-like string — keep as-is (truncated to YYYY-MM-DD).
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        # Accept 'YYYY-MM-DD...' prefixes; reject obvious garbage.
        if len(s) >= 10 and s[4] == "-" and s[7] == "-":
            return s[:10]
        # Numeric string → try epoch path below.
        try:
            value = int(s)
        except ValueError:
            return s  # Unrecognized format; preserve verbatim rather than drop.
    if isinstance(value, (int, float)):
        from datetime import datetime, timezone
        v = float(value)
        # Heuristic: epoch ms vs seconds. Anything > 10^12 is ms.
        if v > 1e12:
            v = v / 1000.0
        try:
            return datetime.fromtimestamp(v, tz=timezone.utc).strftime("%Y-%m-%d")
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _extract_sold_fields(raw: dict[str, Any]) -> dict[str, Any]:
    """Pull sold-mode-only fields (price, date, original-list-price) from raw payload.

    Handles common Zillow/Apify field-name variants:
      - sold_price: `price`, `soldPrice`, `lastSoldPrice`
      - sold_date:  `dateSold`, `soldDate`, `lastSoldDate`, `dateSoldString`
      - original_list_price: `originalListPrice`, `originalPrice`
    """
    sold_price = _parse_price(
        raw.get("soldPrice")
        or raw.get("lastSoldPrice")
        or raw.get("price")
        # Honor an already-normalized value too (idempotent re-normalization).
        or raw.get("sold_price")
    )
    sold_date = _normalize_sold_date(
        raw.get("dateSold")
        or raw.get("soldDate")
        or raw.get("lastSoldDate")
        or raw.get("dateSoldString")
        or raw.get("sold_date")
    )
    original = _parse_price(
        raw.get("originalListPrice")
        or raw.get("originalPrice")
        or raw.get("original_list_price")
    )
    return {
        "sold_price": sold_price,
        "sold_date": sold_date,
        "original_list_price": original,
    }


def _extract_price_info(
    raw: dict[str, Any], is_building: bool
) -> dict[str, int | None]:
    """Extract price information from listing.

    Args:
        raw: Raw listing dict
        is_building: Whether this is a building page

    Returns:
        Dict with price, price_min, price_max
    """
    price = _parse_price(raw.get("price") or raw.get("unformattedPrice"))
    price_min = None
    price_max = None

    if is_building:
        # Buildings may have price ranges instead of single price
        price_range = raw.get("priceRange") or raw.get("rentRange") or {}
        if isinstance(price_range, dict):
            price_min = _parse_price(price_range.get("min"))
            price_max = _parse_price(price_range.get("max"))
        # Also check hdpData for nested price info
        hdp = raw.get("hdpData", {}).get("homeInfo", {})
        if not price_min:
            price_min = _parse_price(hdp.get("priceForHDP") or hdp.get("rentZestimate"))

    return {
        "price": price,
        "price_min": price_min,
        "price_max": price_max,
    }


def _extract_address_data(raw: dict[str, Any]) -> dict[str, Any]:
    """Extract and normalize address data.

    Args:
        raw: Raw listing dict

    Returns:
        Address dict with consistent field names
    """
    address_data = raw.get("address", {})
    if isinstance(address_data, str):
        address_data = {"streetAddress": address_data}
    return address_data


def normalize_zillow_listing(raw: dict[str, Any]) -> dict[str, Any] | None:
    """
    Convert Zillow Apify data to our standard listing format.

    Handles both search results (basic) and detailed results (full descriptions/photos).
    Building pages are returned with is_building_page=True flag.

    Args:
        raw: Raw listing dict from Apify Zillow scraper

    Returns:
        Normalized dict matching database schema
    """
    address_data = _extract_address_data(raw)
    image_urls = _extract_photos(raw)
    contact_info = _extract_contact_info(raw)

    zpid = str(raw.get("zpid", raw.get("id", "")))
    description = raw.get("description", "")

    # Amenities - detailed format has building amenities
    amenities_raw = raw.get("amenities", []) or raw.get("buildingAmenities", [])
    amenities_str = (
        ", ".join(amenities_raw)
        if isinstance(amenities_raw, list)
        else str(amenities_raw or "")
    )

    # Extract listing age data from Zillow
    days_on_zillow = raw.get("daysOnZillow")
    reso_facts = raw.get("resoFacts", {}) or {}
    on_market_date = _parse_on_market_date(reso_facts.get("onMarketDate"))

    # Check if this is a building page (vs individual unit)
    url = _make_full_zillow_url(
        raw.get("detailUrl") or raw.get("hdpUrl") or raw.get("bdpUrl") or raw.get("url")
    )
    is_building = _is_zillow_building_page(url)

    price_info = _extract_price_info(raw, is_building)

    # Detect listing mode (rent vs buy)
    # Preserve existing listing_mode if present (avoids double-normalization
    # stripping "buy" back to "rent" when raw Apify fields are gone)
    listing_mode = raw.get("listing_mode") or _detect_listing_mode(raw)

    # Extract address - search results use addressStreet/addressCity, details use streetAddress/city
    street = (
        raw.get("streetAddress")
        or raw.get("addressStreet")
        or address_data.get("streetAddress", "")
    )
    city = raw.get("city") or raw.get("addressCity") or address_data.get("city", "")
    state = (
        raw.get("state") or raw.get("addressState") or address_data.get("state", "CA")
    )
    zip_code = (
        raw.get("zipcode")
        or raw.get("addressZipcode")
        or address_data.get("zipcode")
        or address_data.get("zip")
    )

    sold_info = _extract_sold_fields(raw) if listing_mode == "sold" else {
        "sold_price": None,
        "sold_date": None,
        "original_list_price": None,
    }

    # Preserve the GreatSchools-derived assigned-schools array as JSON so the
    # Sales tab and school scorer can render it. Accepts the raw 'schools' /
    # 'assignedSchools' Apify field, OR a pre-normalized 'schools_json' string
    # (idempotent re-normalization).
    raw_schools = raw.get("schools") or raw.get("assignedSchools")
    if isinstance(raw_schools, list) and raw_schools:
        schools_json = json.dumps(raw_schools)
    else:
        schools_json = raw.get("schools_json")  # already normalized

    # Policy: never drop fetched data. Persist the full payload (minus our own
    # 'raw_json' if present, to avoid recursive nesting on re-normalization).
    if "raw_json" in raw:
        # Idempotent re-normalization — already have a stored raw_json, keep it.
        raw_json = raw["raw_json"]
    else:
        raw_for_storage = {k: v for k, v in raw.items() if k != "raw_json"}
        try:
            raw_json = json.dumps(raw_for_storage, default=str)
        except (TypeError, ValueError):
            # Last-resort fallback: stringify anything that's not JSON-serializable.
            raw_json = json.dumps({k: str(v) for k, v in raw_for_storage.items()})

    return {
        "source": "zillow",
        "listing_id": f"zillow_{zpid}" if zpid else None,
        "title": raw.get("statusText") or raw.get("homeType") or "Zillow Listing",
        "building_name": raw.get("buildingName") or "",
        "address": street,
        "city": city,
        "state": state,
        "zip_code": zip_code,
        "bedrooms": raw.get("bedrooms") or raw.get("beds"),
        "bathrooms": raw.get("bathrooms") or raw.get("baths"),
        "sqft": raw.get("livingArea") or raw.get("area"),
        "url": url,
        "description": description,
        "amenities": amenities_str,
        "image_urls": ",".join(image_urls) if image_urls else None,
        "latitude": raw.get("latitude") or address_data.get("latitude"),
        "longitude": raw.get("longitude") or address_data.get("longitude"),
        "pets_allowed": _detect_pets_allowed(description, amenities_str),
        "has_yard": _detect_yard(description, amenities_str),
        "days_on_market": days_on_zillow,
        "on_market_date": on_market_date,
        "is_building_page": is_building,
        "listing_mode": listing_mode,
        # Purchase-specific fields
        "hoa_fees": raw.get("monthlyHoaFee"),
        "property_tax": raw.get("propertyTaxRate") or raw.get("annualHomeownersInsurance"),
        "year_built": raw.get("yearBuilt"),
        "lot_size_sqft": raw.get("lotSize") or raw.get("lotAreaValue"),
        # Sold-specific fields
        **sold_info,
        # GreatSchools assigned-schools array (JSON-encoded)
        "schools_json": schools_json,
        # Full raw Apify payload (JSON-encoded) — never drop fetched data
        "raw_json": raw_json,
        **price_info,
        **contact_info,
    }


def _detect_pets_allowed(description: str, amenities: str) -> bool | None:
    """Detect if pets are allowed from text."""
    text = f"{description} {amenities}".lower()

    pet_negative = ["no pets", "no dogs", "no animals", "pet free"]
    pet_positive = [
        "pet friendly",
        "pets allowed",
        "dogs allowed",
        "cats allowed",
        "pet ok",
        "pets ok",
    ]

    for phrase in pet_negative:
        if phrase in text:
            return False
    for phrase in pet_positive:
        if phrase in text:
            return True

    return None  # Unknown


def _detect_yard(description: str, amenities: str) -> bool:
    """Detect if property has yard from text."""
    text = f"{description} {amenities}".lower()
    yard_keywords = [
        "yard",
        "backyard",
        "fenced",
        "private outdoor",
        "garden",
        "lawn",
        "patio",
    ]

    for keyword in yard_keywords:
        if keyword in text:
            return True
    return False


def normalize_from_raw(raw: ApifyListingRaw) -> dict[str, Any]:
    """Normalize a typed ApifyListingRaw to listing dict.

    This is the preferred entry point - accepts typed data.

    Args:
        raw: Typed ApifyListingRaw dataclass

    Returns:
        Normalized dict matching database schema
    """
    # Build URL from detail_url or zpid
    if raw.detail_url:
        url = _make_full_zillow_url(raw.detail_url)
    else:
        url = f"https://www.zillow.com/homes/{raw.zpid}_zpid/"

    # Check if building page
    is_building = _is_zillow_building_page(url)

    # Detect pets/yard from description
    description = raw.description or ""
    pets_allowed = _detect_pets_allowed(description, "") if description else None
    has_yard = _detect_yard(description, "") if description else False

    return {
        "source": "zillow",
        "listing_id": f"zillow_{raw.zpid}",
        "address": raw.street_address or "",
        "city": raw.city or "",
        "state": raw.state or "CA",
        "zip_code": raw.zip_code,
        "price": raw.price,
        "bedrooms": raw.bedrooms,
        "bathrooms": raw.bathrooms,
        "sqft": raw.sqft,
        "latitude": raw.latitude,
        "longitude": raw.longitude,
        "description": raw.description,
        "url": url,
        "image_urls": ",".join(raw.image_urls) if raw.image_urls else None,
        "pets_allowed": pets_allowed,
        "has_yard": has_yard,
        "is_building_page": is_building,
    }
