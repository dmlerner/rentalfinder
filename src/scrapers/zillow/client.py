"""Apify client initialization for Zillow scraping."""

import os

# Check if apify-client is installed
try:
    from apify_client import ApifyClient
except ImportError:
    print("Installing apify-client...")
    import subprocess

    subprocess.check_call(["pip", "install", "apify-client"])
    from apify_client import ApifyClient


def get_client(token: str | None = None) -> ApifyClient:
    """Get Apify client with token from env or argument.

    Args:
        token: Apify API token. If not provided, reads from APIFY_TOKEN env var.

    Returns:
        Configured ApifyClient instance.

    Raises:
        ValueError: If no token available.
    """
    token = token or os.environ.get("APIFY_TOKEN")
    if not token:
        raise ValueError(
            "APIFY_TOKEN not set. Get your token from: "
            "https://console.apify.com/account/integrations"
        )
    return ApifyClient(token)
