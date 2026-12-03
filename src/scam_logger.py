# src/scam_logger.py
"""Log detected scam listings for audit purposes."""

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SCAM_LOG_PATH = Path(__file__).parent.parent / "data" / "scam_log.jsonl"


def log_scam(listing: dict[str, Any], reason: str):
    """Log a detected scam listing."""
    SCAM_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

    entry = {
        "timestamp": datetime.now().isoformat(),
        "url": listing.get("url"),
        "address": listing.get("address"),
        "price": listing.get("price"),
        "reason": reason,
        "source": listing.get("source"),
    }

    with open(SCAM_LOG_PATH, "a") as f:
        f.write(json.dumps(entry) + "\n")

    logger.info(f"Logged scam: {listing.get('url')} - {reason}")


def get_recent_scams(days: int = 30) -> list[dict[str, Any]]:
    """Get scams logged in the last N days."""
    if not SCAM_LOG_PATH.exists():
        return []

    cutoff = datetime.now() - timedelta(days=days)

    scams = []
    with open(SCAM_LOG_PATH) as f:
        for line in f:
            entry = json.loads(line)
            entry_time = datetime.fromisoformat(entry["timestamp"])
            if entry_time >= cutoff:
                scams.append(entry)

    return scams
