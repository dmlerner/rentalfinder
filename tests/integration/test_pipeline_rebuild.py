#!/usr/bin/env python3
"""Test that pipeline can fully rebuild sheet from database state."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import logging
from dataclasses import dataclass

from config import get_config
from src.database import ListingDatabase as Database
from src.models.listing import Listing
from src.sheets import (
    DEFAULT_COLUMN_ORDER,
    SheetsClient,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class ComparisonResult:
    """Result of comparing two sheets."""

    passed: bool
    total_rows: int
    column_results: dict[str, dict]  # column -> {match_count, total, pct, errors}
    format_issues: list[str]
    summary: str


# Column comparison rules
EXACT_MATCH_COLUMNS = [
    "URL",
    "City",
    "Zip",
    "$",
    "Eff$",
    "Bed",
    "Bath",
    "Sqft",
    "Work",
    "Oakdale",
    "Alex",
    "Score",
    "Days",
    "Phone",
    "Contact",
    "Name",
    "Type",
    "Status",
]

# Claude-generated, require high match %
HIGH_MATCH_COLUMNS = {
    "H2O": 0.90,
    "Trash": 0.90,
    "Gas": 0.90,
    "Elec": 0.90,
    "Sewer": 0.90,
    "Net": 0.90,
    "Dog": 0.85,
    "Look": 0.85,
    "Quiet": 0.95,
}

# Just check both non-blank (or both blank)
BOTH_FILLED_COLUMNS = ["Notes", "Desc"]

# Skip these columns in comparison (manually entered or managed separately)
# Last = always today's date on rebuild, First = when first added
SKIP_COLUMNS = ["Rating", "State", "Dana Notes", "Address", "Images", "Last", "First"]


def create_test_sheet(sheets: SheetsClient, name: str = "Pipeline Test") -> int:
    """Create a new sheet in the workbook for testing. Returns sheet ID."""
    request = {
        "addSheet": {
            "properties": {
                "title": name,
            }
        }
    }
    response = sheets.sheet.batchUpdate(
        spreadsheetId=sheets.spreadsheet_id, body={"requests": [request]}
    ).execute()

    sheet_id = response["replies"][0]["addSheet"]["properties"]["sheetId"]
    logger.info(f"Created test sheet '{name}' with ID {sheet_id}")
    return sheet_id


def delete_sheet(sheets: SheetsClient, sheet_id: int):
    """Delete a sheet by ID."""
    request = {"deleteSheet": {"sheetId": sheet_id}}
    sheets.sheet.batchUpdate(
        spreadsheetId=sheets.spreadsheet_id, body={"requests": [request]}
    ).execute()
    logger.info(f"Deleted sheet {sheet_id}")


def get_sheet_data(
    sheets: SheetsClient, sheet_name: str | None = None
) -> tuple[list[str], list[dict]]:
    """Get headers and data from a sheet."""
    range_name = f"'{sheet_name}'!A:ZZ" if sheet_name else "A:ZZ"
    result = (
        sheets.sheet.values()
        .get(spreadsheetId=sheets.spreadsheet_id, range=range_name)
        .execute()
    )

    values = result.get("values", [])
    if not values:
        return [], []

    headers = values[0]
    data = []
    for row in values[1:]:
        row_padded = row + [""] * (len(headers) - len(row))
        data.append(dict(zip(headers, row_padded)))

    return headers, data


def rebuild_to_sheet(sheets: SheetsClient, sheet_name: str, db: Database, config):
    """Rebuild sheet from database state."""
    # Get listings from DB
    listings = db.get_listings()
    listings_with_analysis = [(Listing.from_dict(l), None) for l in listings]

    # Create a temporary SheetsClient pointing to the test sheet
    # We need to write to a specific sheet, so we'll use raw API

    # First, ensure headers exist on test sheet
    headers = DEFAULT_COLUMN_ORDER + ["Dana Notes"]
    range_name = f"'{sheet_name}'!A1"
    sheets.sheet.values().update(
        spreadsheetId=sheets.spreadsheet_id,
        range=range_name,
        valueInputOption="USER_ENTERED",
        body={"values": [headers]},
    ).execute()

    # Build rows from DB
    from datetime import date

    from src.pipeline.output_phase import (
        _calc_effective_rent,
        _calc_overall,
        _format_directions_link,
        _format_maps_link,
        _to_single_line,
        _to_str,
        _util_symbol,
    )

    today = date.today().isoformat()
    rows = []

    target_cities = ["Oakdale", "Riverton", "Fairview", "Springfield", "Lakewood"]

    for listing, _ in listings_with_analysis:
        if listing.city and listing.city not in target_cities:
            continue
        if listing.price and listing.price > 2500:
            continue

        dog_score = listing.dog_score or 3
        aesthetics = listing.aesthetics or 3
        overall = _calc_overall(listing, None)

        row = {
            "Address": _format_maps_link(
                listing.address, listing.city, listing.zip_code
            ),
            "Rating": "",  # Manual
            "State": "",  # Manual
            "URL": listing.url or "",
            "City": _to_str(listing.city),
            "Zip": _to_str(listing.zip_code),
            "$": _to_str(listing.price),
            "Eff$": _to_str(_calc_effective_rent(listing)),
            "Bed": _to_str(listing.bedrooms),
            "Bath": _to_str(listing.bathrooms),
            "Sqft": _to_str(listing.sqft),
            "Dog": _to_str(dog_score),
            "Look": _to_str(aesthetics),
            "Quiet": _to_str(listing.noise_score),
            "Work": _format_directions_link(
                listing.drive_time_minutes,
                listing.address,
                listing.city,
                listing.zip_code,
                "work",
            ),
            "Oakdale": _format_directions_link(
                listing.drive_time_oakdale,
                listing.address,
                listing.city,
                listing.zip_code,
                "oakdale",
            ),
            "Alex": _format_directions_link(
                listing.drive_time_pine_hills,
                listing.address,
                listing.city,
                listing.zip_code,
                "pine_hills",
            ),
            "Score": _to_str(overall),
            "Days": _to_str(listing.days_on_market),
            "Images": "",  # Managed by image_phase
            "H2O": _util_symbol(listing.util_water),
            "Trash": _util_symbol(listing.util_trash),
            "Gas": _util_symbol(listing.util_gas),
            "Elec": _util_symbol(listing.util_electric),
            "Sewer": _util_symbol(listing.util_sewer),
            "Net": _util_symbol(listing.util_internet),
            "Phone": _to_str(listing.contact_phone),
            "Contact": _to_str(listing.contact_name),
            "Name": _to_str(listing.building_name),
            "Type": _to_str(listing.title),
            "Last": today,
            "First": "",
            "Desc": _to_single_line(listing.description),
            "Notes": _to_str(listing.dog_notes),
            "Dana Notes": "",  # Manual
            "Status": "AVAILABLE",
        }
        rows.append([row.get(h, "") for h in headers])

    # Write data
    if rows:
        range_name = f"'{sheet_name}'!A2"
        sheets.sheet.values().update(
            spreadsheetId=sheets.spreadsheet_id,
            range=range_name,
            valueInputOption="USER_ENTERED",
            body={"values": rows},
        ).execute()

    logger.info(f"Wrote {len(rows)} rows to test sheet")
    return len(rows)


def compare_sheets(
    original_data: list[dict], rebuilt_data: list[dict]
) -> ComparisonResult:
    """Compare original sheet with rebuilt sheet."""

    # Index by URL for comparison
    original_by_url = {r.get("URL", ""): r for r in original_data if r.get("URL")}
    rebuilt_by_url = {r.get("URL", ""): r for r in rebuilt_data if r.get("URL")}

    common_urls = set(original_by_url.keys()) & set(rebuilt_by_url.keys())

    column_results = {}
    all_columns = set()
    for r in original_data + rebuilt_data:
        all_columns.update(r.keys())

    for col in all_columns:
        if col in SKIP_COLUMNS:
            continue

        matches = 0
        total = 0
        errors = []

        for url in common_urls:
            orig_val = original_by_url[url].get(col, "")
            rebuilt_val = rebuilt_by_url[url].get(col, "")
            total += 1

            if col in EXACT_MATCH_COLUMNS:
                if orig_val == rebuilt_val:
                    matches += 1
                elif orig_val != rebuilt_val:
                    errors.append(f"{url[:50]}: '{orig_val}' vs '{rebuilt_val}'")

            elif col in HIGH_MATCH_COLUMNS:
                if orig_val == rebuilt_val:
                    matches += 1
                else:
                    errors.append(f"{url[:50]}: '{orig_val}' vs '{rebuilt_val}'")

            elif col in BOTH_FILLED_COLUMNS:
                orig_filled = bool(orig_val and orig_val.strip())
                rebuilt_filled = bool(rebuilt_val and rebuilt_val.strip())
                if orig_filled == rebuilt_filled:
                    matches += 1
                else:
                    errors.append(
                        f"{url[:50]}: filled={orig_filled} vs {rebuilt_filled}"
                    )
            else:
                # Unknown column - just track
                if orig_val == rebuilt_val:
                    matches += 1

        pct = (matches / total * 100) if total > 0 else 100
        column_results[col] = {
            "match_count": matches,
            "total": total,
            "pct": pct,
            "errors": errors[:5],  # Limit errors shown
        }

    # Check pass/fail
    passed = True
    issues = []

    for col in EXACT_MATCH_COLUMNS:
        if col in column_results and column_results[col]["pct"] < 100:
            passed = False
            issues.append(
                f"{col}: {column_results[col]['pct']:.1f}% match (expected 100%)"
            )

    for col, threshold in HIGH_MATCH_COLUMNS.items():
        if col in column_results and column_results[col]["pct"] < threshold * 100:
            passed = False
            issues.append(
                f"{col}: {column_results[col]['pct']:.1f}% match (expected {threshold * 100}%)"
            )

    summary_lines = [
        f"Compared {len(common_urls)} listings",
        f"Original: {len(original_data)} rows, Rebuilt: {len(rebuilt_data)} rows",
    ]

    for col, result in sorted(column_results.items()):
        status = "✓" if result["pct"] >= 95 else "✗" if result["pct"] < 80 else "~"
        summary_lines.append(
            f"  {status} {col}: {result['pct']:.1f}% ({result['match_count']}/{result['total']})"
        )

    if issues:
        summary_lines.append("\nIssues:")
        for issue in issues:
            summary_lines.append(f"  - {issue}")

    return ComparisonResult(
        passed=passed,
        total_rows=len(common_urls),
        column_results=column_results,
        format_issues=[],
        summary="\n".join(summary_lines),
    )


def check_formatting(sheets: SheetsClient, sheet_name: str) -> list[str]:
    """Check that formatting is correctly applied."""
    issues = []

    # Get sheet metadata
    response = sheets.sheet.get(
        spreadsheetId=sheets.spreadsheet_id, includeGridData=False
    ).execute()

    # Find our sheet
    test_sheet = None
    for sheet in response.get("sheets", []):
        if sheet["properties"]["title"] == sheet_name:
            test_sheet = sheet
            break

    if not test_sheet:
        issues.append(f"Sheet '{sheet_name}' not found")
        return issues

    # Check conditional formatting rules exist
    # (Would need includeGridData=True for full check)

    # Check headers match expected
    headers, _ = get_sheet_data(sheets, sheet_name)
    expected = DEFAULT_COLUMN_ORDER + ["Dana Notes"]

    missing = set(expected) - set(headers)
    extra = set(headers) - set(expected)

    if missing:
        issues.append(f"Missing columns: {missing}")
    if extra:
        issues.append(f"Extra columns: {extra}")

    return issues


def run_pipeline_rebuild_test():
    """Run the full pipeline rebuild test."""
    config = get_config()
    sheets = SheetsClient(config.sheet_id, config.google_credentials_path)
    db = Database()

    test_sheet_name = "Pipeline Test (auto-delete)"
    test_sheet_id = None

    try:
        # 1. Get original sheet data
        logger.info("Reading original sheet...")
        orig_headers, orig_data = get_sheet_data(sheets)
        logger.info(f"Original: {len(orig_data)} rows, {len(orig_headers)} columns")

        # 2. Create test sheet
        logger.info("Creating test sheet...")
        test_sheet_id = create_test_sheet(sheets, test_sheet_name)

        # 3. Rebuild from DB
        logger.info("Rebuilding from database...")
        row_count = rebuild_to_sheet(sheets, test_sheet_name, db, config)

        # 4. Get rebuilt data
        logger.info("Reading rebuilt sheet...")
        rebuilt_headers, rebuilt_data = get_sheet_data(sheets, test_sheet_name)
        logger.info(
            f"Rebuilt: {len(rebuilt_data)} rows, {len(rebuilt_headers)} columns"
        )

        # 5. Compare
        logger.info("Comparing sheets...")
        result = compare_sheets(orig_data, rebuilt_data)

        # 6. Check formatting
        format_issues = check_formatting(sheets, test_sheet_name)
        result.format_issues = format_issues

        # 7. Report
        print("\n" + "=" * 60)
        print("PIPELINE REBUILD TEST RESULTS")
        print("=" * 60)
        print(result.summary)

        if format_issues:
            print("\nFormatting Issues:")
            for issue in format_issues:
                print(f"  - {issue}")

        print("\n" + "=" * 60)
        print(f"RESULT: {'PASSED' if result.passed else 'FAILED'}")
        print("=" * 60)

        return result.passed

    finally:
        # Cleanup
        if test_sheet_id:
            logger.info("Cleaning up test sheet...")
            delete_sheet(sheets, test_sheet_id)


if __name__ == "__main__":
    success = run_pipeline_rebuild_test()
    sys.exit(0 if success else 1)
