"""Normalizer helper for Zillow listings."""

from src.pipeline.apify_normalizer import normalize_zillow_listing


def get_normalizer():
    """Get the normalize_zillow_listing function.

    This wrapper exists for backwards compatibility.
    """
    return normalize_zillow_listing
