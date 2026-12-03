"""Check if Craigslist listings are still active."""

import logging
from enum import Enum

import requests

logger = logging.getLogger(__name__)


class FreshnessResult(Enum):
    ACTIVE = "active"
    EXPIRED = "expired"
    UNKNOWN = "unknown"


# Patterns that indicate a deleted/expired listing
EXPIRED_PATTERNS = [
    "this posting has been deleted",
    "this posting has been flagged",
    "this posting has expired",
    "posting not found",
]


def check_craigslist_freshness(url: str, timeout: int = 10) -> FreshnessResult:
    """
    Check if a Craigslist listing URL is still active.

    Args:
        url: The Craigslist listing URL
        timeout: Request timeout in seconds

    Returns:
        FreshnessResult indicating if listing is ACTIVE, EXPIRED, or UNKNOWN
    """
    # Only check Craigslist URLs
    if "craigslist.org" not in url:
        return FreshnessResult.UNKNOWN

    try:
        response = requests.get(
            url,
            timeout=timeout,
            headers={"User-Agent": "Mozilla/5.0 (compatible; rental-checker)"},
        )

        # 404 = definitely expired
        if response.status_code == 404:
            return FreshnessResult.EXPIRED

        # 410 Gone = definitely expired
        if response.status_code == 410:
            return FreshnessResult.EXPIRED

        # Check for "deleted" or "flagged" content
        if response.status_code == 200:
            content_lower = response.text.lower()
            for pattern in EXPIRED_PATTERNS:
                if pattern in content_lower:
                    return FreshnessResult.EXPIRED
            return FreshnessResult.ACTIVE

        # Other status codes = unknown
        return FreshnessResult.UNKNOWN

    except Exception as e:
        logger.warning(f"Error checking freshness for {url}: {e}")
        return FreshnessResult.UNKNOWN


def check_freshness_batch(
    urls: list[str], timeout: int = 10
) -> list[tuple[str, FreshnessResult]]:
    """
    Check freshness of multiple URLs.

    Args:
        urls: List of URLs to check
        timeout: Request timeout per URL

    Returns:
        List of (url, result) tuples
    """
    results = []
    for url in urls:
        result = check_craigslist_freshness(url, timeout)
        results.append((url, result))
        logger.debug(f"Freshness check: {url[:50]}... = {result.value}")
    return results
