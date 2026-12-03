"""Builder for the per-user 'Sales' tab — recently-sold comparables.

Sold listings flow through the same Claude analysis + scoring pipeline as
active listings (see weekly_pipeline._get_eligible_listings). The Sales tab
mirrors the Listings tab column-for-column so per-listing scores are
directly comparable across active and sold, with a handful of
sold-specific columns prepended:

- `Sold Date`, `Sold Price`, `$/Sqft`, `Original List`, `Days on Market`
  identify the transaction.
- `GS` is the compact GreatSchools per-level display ("ES:10 / MS:7 / HS:9");
  the standard `Schools` column carries the same CAASPP-based 0-100 academic
  score used on the Listings tab so a sold home can be directly compared
  to active listings on schools quality.

`Status`, `Rating`, `State` from the Listings tab are dropped — sold homes
aren't actionable inventory.
"""

from __future__ import annotations

from typing import Any

from src.pipeline.output.row_builder import build_sheet_row_for_user
from src.pipeline.output.sheet_builder import analysis_model_to_dict

# Columns unique to the Sales tab, in the order they appear at the front.
SOLD_PREFIX_COLUMNS = [
    "Sold Date",
    "Sold Price",
    "$/Sqft",
    "Original List",
    "Days on Market",
    "GS",
]

# Columns from the Listings tab that don't apply to sold homes.
_DROP_FROM_USER_COLUMNS = {"Rating", "State", "Status"}


def get_sold_sheet_columns(user_columns: list[str]) -> list[str]:
    """Return the column order for the Sales tab.

    `SOLD_PREFIX_COLUMNS` lead, followed by the user's normal Listings-tab
    column set with non-applicable columns dropped.
    """
    seen: set[str] = set(SOLD_PREFIX_COLUMNS)
    cols = list(SOLD_PREFIX_COLUMNS)
    for col in user_columns:
        if col in seen or col in _DROP_FROM_USER_COLUMNS:
            continue
        cols.append(col)
        seen.add(col)
    return cols


def _format_dollar(value: float | int | None) -> str:
    if value is None:
        return ""
    try:
        return f"${int(value):,}"
    except (TypeError, ValueError):
        return ""


def _format_price_per_sqft(price: float | int | None, sqft: float | int | None) -> str:
    if not price or not sqft:
        return ""
    try:
        return f"${int(round(float(price) / float(sqft))):,}"
    except (TypeError, ValueError, ZeroDivisionError):
        return ""


def _format_greatschools(listing: dict[str, Any]) -> str:
    """Render zoned schools compactly: 'ES:8 / MS:6 / HS:9'.

    Reads `schools_json` (DB column) or the live `schools` / `assignedSchools`
    field if available. Returns empty when no rating data is found.
    """
    schools = listing.get("schools") or listing.get("assignedSchools")
    if isinstance(schools, str):
        try:
            import json as _json
            schools = _json.loads(schools)
        except (ValueError, TypeError):
            schools = []
    if not schools:
        raw = listing.get("schools_json")
        if raw:
            try:
                import json as _json
                schools = _json.loads(raw)
            except (ValueError, TypeError):
                schools = []
    if not isinstance(schools, list):
        return ""

    by_level: dict[str, int] = {}
    for s in schools:
        level = (s.get("level") or "").strip().lower()
        rating = s.get("rating")
        if level in ("elementary", "middle", "high") and rating is not None:
            by_level.setdefault(level, rating)

    parts = []
    for label, key in (("ES", "elementary"), ("MS", "middle"), ("HS", "high")):
        if key in by_level:
            parts.append(f"{label}:{by_level[key]}")
    return " / ".join(parts)


def build_sold_sheet_rows(
    listings: list[dict[str, Any]],
    *,
    analysis_store=None,
    user_id: str = "",
    max_budget: int = 999_999_999,
    target_budget: int = 0,
    target_cities: list[str] | None = None,
    scoring_weights: dict[str, float] | None = None,
    commute_weights: dict[str, float] | None = None,
    commute_destinations: list[dict] | None = None,
    demographics_weights: dict[str, float] | None = None,
    user_config=None,
) -> list[dict[str, str]]:
    """Build rows for the Sales tab.

    Each row contains the full Listings-tab row (Address / scores / demographics)
    plus the sold-specific prefix columns. Sorted by sold_date descending.

    Args:
        listings: Sold-mode listing dicts.
        analysis_store: Optional AnalysisStore; if present, looks up user-specific
            Claude analysis. When absent, the row builder falls back to the
            shared `listings.aesthetics` / `listings.dog_score` columns.
        user_id: Active user (for analysis_store lookup and the Notes column).
        max_budget, target_budget, target_cities, *weights: Same semantics as
            build_sheet_row_for_user.

    Returns:
        List of row dicts keyed by SOLD_PREFIX_COLUMNS + the standard Listings
        columns, sorted by sold_date descending (empty/missing dates last).
    """
    user_scorer = None
    custom_columns: list[dict] = []
    if user_config is not None:
        from src.scoring.user_scorer import UserScorer
        user_scorer = UserScorer(user_config)
        custom_columns = user_config.sheet_custom_columns or []

    rows: list[dict[str, str]] = []
    for listing in listings:
        user_analysis = None
        if analysis_store is not None:
            listing_id = listing.get("id")
            if listing_id:
                model = analysis_store.get_analysis(user_id, listing_id)
                if model:
                    user_analysis = analysis_model_to_dict(model)

        custom_scores = None
        if user_scorer is not None and custom_columns:
            try:
                custom_scores = user_scorer.calculate_custom_scores(listing)
            except Exception:
                custom_scores = None

        row = build_sheet_row_for_user(
            listing,
            user_analysis,
            user_id,
            max_budget=max_budget,
            target_budget=target_budget,
            target_cities=target_cities,
            scoring_weights=scoring_weights,
            commute_weights=commute_weights,
            commute_destinations=commute_destinations,
            demographics_weights=demographics_weights,
            custom_scores=custom_scores,
            custom_columns=custom_columns or None,
        )

        sold_price = listing.get("sold_price") or listing.get("price")
        sqft = listing.get("sqft")
        row["Sold Date"] = str(listing.get("sold_date") or "")
        row["Sold Price"] = _format_dollar(sold_price)
        row["$/Sqft"] = _format_price_per_sqft(sold_price, sqft)
        row["Original List"] = _format_dollar(listing.get("original_list_price"))
        dom = listing.get("days_on_market")
        row["Days on Market"] = str(dom) if dom is not None else ""
        row["GS"] = _format_greatschools(listing)

        # Status doesn't apply to sold homes — strip it so the column reads
        # cleanly if the caller's column list happens to include "Status".
        row.pop("Status", None)

        rows.append(row)

    rows.sort(key=lambda r: r.get("Sold Date") or "", reverse=True)
    return rows


# Backwards-compat shim. The list of expected columns moved to get_sold_sheet_columns()
# because they're now user-driven (depend on hidden_columns, commute_destinations,
# scoring_weights). Old callers that import the constant get a sensible default.
SOLD_SHEET_COLUMNS = SOLD_PREFIX_COLUMNS + [
    "Address", "URL", "City", "Zip", "$", "Bed", "Bath", "Sqft",
    "Dog", "Look", "Value", "$Score", "Size", "Quiet", "Demo", "Schools", "Score", "AI",
    "White%", "Black%", "Asian%", "Hisp%",
    "Year", "Lot", "Type", "Notes",
]
