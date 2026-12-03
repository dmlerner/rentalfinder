"""Flatten igolaizola/zillow-scraper-ppe output to maxcopell-compatible format.

The existing normalizer (apify_normalizer.py) expects flat fields like
`price=2050`, `addressCity="Oakdale"`, `statusType="FOR_RENT"`.
The igolaizola actor returns nested data like `price={"value": 2050}`,
`address={"city": "Oakdale"}`, `listing={"listingStatus": "forRent"}`.

This module bridges the two formats so the normalizer doesn't need to change.
"""

import re
from typing import Any

_STATUS_MAP = {
    "forrent": "FOR_RENT",
    "forsale": "FOR_SALE",
}


def _build_zillow_detail_url(zpid: int | str, street: str | None) -> str:
    """Build a proper Zillow detail URL with address slug.

    maxcopell/zillow-detail-scraper requires the format:
        https://www.zillow.com/homedetails/123-Main-St/12345678_zpid/

    igolaizola only returns the short form:
        https://www.zillow.com/homedetails/12345678_zpid/
    """
    if street and street.lower() not in ("(undisclosed address)", ""):
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", street).strip("-")
        return f"https://www.zillow.com/homedetails/{slug}/{zpid}_zpid/"
    return f"https://www.zillow.com/homedetails/{zpid}_zpid/"


def flatten_igolaizola_result(raw: dict[str, Any]) -> dict[str, Any]:
    """Convert igolaizola nested output to flat maxcopell-compatible format.

    Preserves all original fields and adds flat aliases that the normalizer expects.
    """
    flat: dict[str, Any] = {}
    flat.update(raw)

    # Price: nested dict → int
    price_val = raw.get("price")
    if isinstance(price_val, dict):
        flat["price"] = price_val.get("value")

    # Address: nested dict → flat fields
    address = raw.get("address")
    if isinstance(address, dict):
        flat["addressStreet"] = address.get("streetAddress")
        flat["addressCity"] = address.get("city")
        flat["addressState"] = address.get("state")
        flat["addressZipcode"] = address.get("zipcode")

    # zpid: int → str
    zpid = raw.get("zpid")
    if zpid is not None:
        flat["zpid"] = str(zpid)

    # Status: listing.listingStatus → statusType
    listing_status = (
        raw.get("hdpView", {}).get("listingStatus")
        or raw.get("listing", {}).get("listingStatus")
        or ""
    )
    flat["statusType"] = _STATUS_MAP.get(listing_status.lower(), listing_status.upper())

    # Photos: media.allPropertyPhotos.highResolution[0] → imgSrc
    media = raw.get("media", {})
    all_photos = media.get("allPropertyPhotos", {})
    hi_res = all_photos.get("highResolution", []) if isinstance(all_photos, dict) else []
    if hi_res:
        flat["imgSrc"] = hi_res[0]
    else:
        photo_links = media.get("propertyPhotoLinks", {})
        flat["imgSrc"] = photo_links.get("highResolutionLink") if isinstance(photo_links, dict) else None

    # Detail URL: build proper URL with address slug for maxcopell detail scraper
    street = address.get("streetAddress") if isinstance(address, dict) else None
    raw_url = raw.get("url") or raw.get("hdpView", {}).get("hdpUrl")
    if zpid is not None and street and street.lower() not in ("(undisclosed address)", ""):
        flat["detailUrl"] = _build_zillow_detail_url(zpid, street)
    elif raw_url:
        flat["detailUrl"] = raw_url
    elif zpid is not None:
        flat["detailUrl"] = _build_zillow_detail_url(zpid, street)
    else:
        flat["detailUrl"] = None

    return flat
