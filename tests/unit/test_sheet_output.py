#!/usr/bin/env python3
"""Standalone sheet output test - no Claude, creates test sheet for inspection."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from typing import Any

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

from config import get_config
from src.database import ListingDatabase as Database
from src.models.listing import Listing
from src.sheets import SheetsClient

TEST_SHEET_NAME = "_TEST_OUTPUT_SHEET"
TARGET_CITIES = ["Oakdale", "Riverton", "Fairview", "Springfield", "Lakewood"]
MAX_BUDGET = 2000


def get_sheets_service(credentials_path: str):
    """Get Google Sheets API service."""
    creds = Credentials.from_service_account_file(
        credentials_path, scopes=["https://www.googleapis.com/auth/spreadsheets"]
    )
    return build("sheets", "v4", credentials=creds)


def find_test_sheet(service, spreadsheet_id: str) -> int | None:
    """Find test sheet by name, return sheet ID or None."""
    spreadsheet = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    for sheet in spreadsheet.get("sheets", []):
        if sheet["properties"]["title"] == TEST_SHEET_NAME:
            return sheet["properties"]["sheetId"]
    return None


def delete_sheet(service, spreadsheet_id: str, sheet_id: int):
    """Delete a sheet by ID."""
    service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={"requests": [{"deleteSheet": {"sheetId": sheet_id}}]},
    ).execute()


def create_test_sheet(service, spreadsheet_id: str) -> int:
    """Create test sheet, return sheet ID."""
    result = (
        service.spreadsheets()
        .batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={
                "requests": [{"addSheet": {"properties": {"title": TEST_SHEET_NAME}}}]
            },
        )
        .execute()
    )
    return result["replies"][0]["addSheet"]["properties"]["sheetId"]


def run_output_phase(sheets_client: SheetsClient, db: Database) -> dict[str, Any]:
    """Run output phase without Claude - use existing DB analysis."""
    from src.pipeline.output_phase import update_sheet

    listings_with_analysis = []
    for listing_dict in db.get_listings():
        listing = Listing.from_dict(listing_dict)
        listings_with_analysis.append((listing, None))

    return update_sheet(
        sheets_client=sheets_client,
        listings_with_analysis=listings_with_analysis,
        target_cities=TARGET_CITIES,
        max_budget=MAX_BUDGET,
    )


def validate_sheet(sheets_client: SheetsClient) -> list[str]:
    """Validate sheet contents, return list of issues."""
    issues = []

    rows = sheets_client.read_all()

    # Check row count
    if len(rows) == 0:
        issues.append("FAIL: No rows in sheet")
        return issues

    print(f"Row count: {len(rows)}")

    # Expected columns (from DEFAULT_COLUMN_ORDER in sheets_client.py)
    expected_cols = [
        "Status",
        "City",
        "Zip",
        "$",
        "Eff$",
        "Bed",
        "Bath",
        "Sqft",
        "Dog",
        "Notes",
        "Look",
        "Score",
        "Work",
        "Oakdale",
        "Alex",
        "URL",
        "Address",
        "Type",
    ]

    first_row = rows[0]
    for col in expected_cols:
        if col not in first_row:
            issues.append(f"FAIL: Missing column '{col}'")

    # Check data quality
    total = len(rows)
    checks = {
        "$": lambda r: r.get("$") and r.get("$") != "",
        "City": lambda r: r.get("City") and r.get("City") != "",
        "URL": lambda r: r.get("URL") and r.get("URL").startswith("http"),
        "Dog": lambda r: r.get("Dog") and r.get("Dog") != "",
        "Score": lambda r: r.get("Score") and r.get("Score") != "",
    }

    for field, check in checks.items():
        filled = sum(1 for r in rows if check(r))
        pct = (filled / total) * 100
        status = "OK" if pct >= 80 else "WARN" if pct >= 50 else "FAIL"
        print(f"  {field}: {pct:.1f}% ({filled}/{total}) [{status}]")
        if pct < 50:
            issues.append(f"FAIL: {field} only {pct:.1f}% filled")

    # Check no apartment units leaked through
    unit_count = sum(1 for r in rows if r.get("Type") == "unit")
    if unit_count > 0:
        issues.append(
            f"FAIL: {unit_count} apartment units in sheet (should be filtered)"
        )
    else:
        print("  Units filtered: OK (0 apartment units)")

    # Check no RV/parking listings
    rv_count = 0
    for r in rows:
        title = (r.get("Title") or "").lower()
        desc = (r.get("Description") or "").lower()
        if any(
            kw in title or kw in desc
            for kw in ["rv space", "rv parking", "parking space"]
        ):
            rv_count += 1
    if rv_count > 0:
        issues.append(
            f"FAIL: {rv_count} RV/parking listings in sheet (should be filtered)"
        )
    else:
        print("  RV/parking filtered: OK")

    # Check sorting (NEW first, then by score)
    statuses = [r.get("Status", "") for r in rows]
    new_indices = [i for i, s in enumerate(statuses) if s == "NEW"]
    other_indices = [i for i, s in enumerate(statuses) if s != "NEW"]
    if new_indices and other_indices and max(new_indices) > min(other_indices):
        issues.append("WARN: NEW listings not sorted to top")
    else:
        print("  Sorting: OK (NEW first)")

    # Check scores are numeric where present
    non_numeric_scores = 0
    for r in rows:
        score = r.get("Score", "")
        if score and score != "":
            try:
                float(score)
            except ValueError:
                non_numeric_scores += 1
    if non_numeric_scores > 0:
        issues.append(f"WARN: {non_numeric_scores} non-numeric scores")
    else:
        print("  Score format: OK (all numeric)")

    # Check Images column is empty (not overwritten with junk)
    # Images should only be set by image_phase, not output_phase
    images_with_util_symbols = 0
    for r in rows:
        images = r.get("Images", "")
        if images in ("✓", "✗"):
            images_with_util_symbols += 1
    if images_with_util_symbols > 0:
        issues.append(
            f"FAIL: {images_with_util_symbols} rows have utility symbols in Images column"
        )
    else:
        print("  Images column: OK (not corrupted)")

    return issues


def main():
    print("=" * 60)
    print("Sheet Output Test")
    print("=" * 60)

    config = get_config()
    service = get_sheets_service(config.google_credentials_path)

    # 1. Delete existing test sheet if present
    print("\n1. Cleaning up old test sheet...")
    existing_id = find_test_sheet(service, config.sheet_id)
    if existing_id:
        delete_sheet(service, config.sheet_id, existing_id)
        print(f"   Deleted existing test sheet (ID: {existing_id})")
    else:
        print("   No existing test sheet")

    # 2. Create new test sheet
    print("\n2. Creating test sheet...")
    test_sheet_id = create_test_sheet(service, config.sheet_id)
    print(f"   Created '{TEST_SHEET_NAME}' (ID: {test_sheet_id})")

    # 3. Create SheetsClient pointing to test sheet
    print("\n3. Running output phase...")
    sheets_client = SheetsClient(
        config.sheet_id, config.google_credentials_path, sheet_name=TEST_SHEET_NAME
    )
    db = Database()

    stats = run_output_phase(sheets_client, db)
    print(f"   Stats: {stats}")

    # 4. Validate
    print("\n4. Validating sheet...")
    issues = validate_sheet(sheets_client)

    # 5. Summary
    print("\n" + "=" * 60)
    if issues:
        print(f"ISSUES FOUND: {len(issues)}")
        for issue in issues:
            print(f"  - {issue}")
        print("\nTest sheet preserved for inspection: " + TEST_SHEET_NAME)
        return 1
    else:
        print("ALL CHECKS PASSED")
        print(f"\nTest sheet preserved for inspection: {TEST_SHEET_NAME}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
