"""Data quality checking for sheet data."""

import logging
from typing import Any

logger = logging.getLogger(__name__)

# Key columns to check for data quality (new short names)
KEY_COLUMNS = ("$", "Bed", "Bath", "Sqft", "Dog", "Score")

# Critical columns that MUST have data for Claude analysis to work
CRITICAL_COLUMNS = ("Desc", "URL", "$")

# Minimum % of listings that must have descriptions for Claude analysis
DESCRIPTION_THRESHOLD = 30

# Quality threshold - alert if below this percentage
QUALITY_THRESHOLD = 50


class DataQualityChecker:
    """Check data quality of spreadsheet rows."""

    @staticmethod
    def check(
        rows: list[dict[str, str]], columns: tuple = KEY_COLUMNS
    ) -> dict[str, Any]:
        """Check data quality and return detailed stats."""
        if not rows:
            return {
                "total": 0,
                "quality_pct": 0,
                "columns": {},
                "issues": ["No rows in sheet"],
            }

        stats = {"total": len(rows), "columns": {}, "issues": []}

        for col in columns:
            filled, empty = DataQualityChecker._count_column(rows, col)
            pct = (filled / len(rows)) * 100
            stats["columns"][col] = {
                "filled": filled,
                "empty": empty,
                "pct": round(pct, 1),
            }

        # Calculate overall quality
        total_pct = sum(c["pct"] for c in stats["columns"].values()) / len(columns)
        stats["quality_pct"] = round(total_pct, 1)

        # Flag issues
        if stats["quality_pct"] <= QUALITY_THRESHOLD:
            stats["issues"].append(
                f"Overall data quality {stats['quality_pct']}% is below {QUALITY_THRESHOLD}% threshold"
            )

        for col, col_stats in stats["columns"].items():
            if col_stats["pct"] < 30:
                stats["issues"].append(
                    f"Column '{col}' is only {col_stats['pct']}% filled ({col_stats['empty']} empty)"
                )

        return stats

    @staticmethod
    def _count_column(rows: list[dict], col: str) -> tuple:
        """Count filled and empty values for a column."""
        filled = 0
        empty = 0
        for row in rows:
            val = row.get(col, "")
            if DataQualityChecker._is_filled(val):
                filled += 1
            else:
                empty += 1
        return filled, empty

    @staticmethod
    def _is_filled(val) -> bool:
        """Check if a value is considered 'filled' (not empty/None/0)."""
        if val is None:
            return False
        val_str = str(val).strip()
        if not val_str or val_str == "None" or val_str == "0":
            return False
        return True

    @staticmethod
    def log_stats(stats: dict[str, Any]) -> None:
        """Log data quality statistics."""
        logger.info(f"Data quality check: {stats['quality_pct']}% overall")
        for col, col_stats in stats["columns"].items():
            logger.info(
                f"  {col}: {col_stats['pct']}% filled ({col_stats['filled']}/{stats['total']})"
            )

        if stats["issues"]:
            for issue in stats["issues"]:
                logger.warning(f"Data quality issue: {issue}")

    @staticmethod
    def check_critical(
        rows: list[dict[str, str]], columns: tuple = CRITICAL_COLUMNS
    ) -> dict[str, Any]:
        """
        Check critical columns required for Claude analysis.

        Returns stats with 'is_critical_failure' flag if data is too incomplete.
        """
        if not rows:
            return {
                "total": 0,
                "is_critical_failure": True,
                "columns": {},
                "issues": ["No rows to check"],
            }

        stats = {
            "total": len(rows),
            "columns": {},
            "issues": [],
            "is_critical_failure": False,
        }

        for col in columns:
            filled, empty = DataQualityChecker._count_column(rows, col)
            pct = (filled / len(rows)) * 100
            stats["columns"][col] = {
                "filled": filled,
                "empty": empty,
                "pct": round(pct, 1),
            }

        # Check description specifically - critical for Claude analysis
        desc_stats = stats["columns"].get("Description", {"pct": 0})
        if desc_stats["pct"] < DESCRIPTION_THRESHOLD:
            stats["issues"].append(
                f"CRITICAL: Only {desc_stats['pct']}% of listings have descriptions "
                f"(need {DESCRIPTION_THRESHOLD}% for Claude analysis)"
            )
            stats["is_critical_failure"] = True

        # Check URL - must have all URLs
        url_stats = stats["columns"].get("URL", {"pct": 0})
        if url_stats["pct"] < 95:
            stats["issues"].append(
                f"CRITICAL: Only {url_stats['pct']}% of listings have URLs"
            )
            stats["is_critical_failure"] = True

        # Check price - should have most prices
        price_stats = stats["columns"].get("$", {"pct": 0})
        if price_stats["pct"] < 80:
            stats["issues"].append(
                f"WARNING: Only {price_stats['pct']}% of listings have prices"
            )

        return stats


class DataQualityError(Exception):
    """Raised when data quality is critically low."""

    pass


def check_listing_quality(listings: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Check quality of raw listing data (database format, not sheet format).

    Args:
        listings: List of listing dicts from database

    Returns:
        Dict with quality stats and is_critical_failure flag
    """
    if not listings:
        return {
            "total": 0,
            "is_critical_failure": True,
            "issues": ["No listings to check"],
            "columns": {},
        }

    stats = {
        "total": len(listings),
        "columns": {},
        "issues": [],
        "is_critical_failure": False,
    }

    # Check key fields for listings
    fields_to_check = [
        ("description", DESCRIPTION_THRESHOLD, "descriptions"),
        ("url", 95, "URLs"),
        ("price", 80, "prices"),
        ("city", 80, "cities"),
    ]

    for field, threshold, label in fields_to_check:
        filled = sum(1 for l in listings if l.get(field) and str(l.get(field)).strip())
        pct = (filled / len(listings)) * 100
        stats["columns"][field] = {"filled": filled, "pct": round(pct, 1)}

        if pct < threshold:
            is_critical = field in ("description", "url")
            prefix = "CRITICAL" if is_critical else "WARNING"
            stats["issues"].append(
                f"{prefix}: Only {pct:.1f}% of listings have {label} (need {threshold}%)"
            )
            if is_critical:
                stats["is_critical_failure"] = True

    # Log results
    logger.info(f"Listing quality check: {len(listings)} listings")
    for field, field_stats in stats["columns"].items():
        logger.info(
            f"  {field}: {field_stats['pct']}% filled ({field_stats['filled']}/{len(listings)})"
        )

    if stats["issues"]:
        for issue in stats["issues"]:
            if "CRITICAL" in issue:
                logger.error(issue)
            else:
                logger.warning(issue)

    return stats
