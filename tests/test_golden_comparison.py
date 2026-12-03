#!/usr/bin/env python3
"""
Test that compares Listings sheet output to Golden sheet.

Usage:
    python tests/test_golden_comparison.py                   # Compare Listings to Golden
    python tests/test_golden_comparison.py --refresh-golden   # Copy Listings -> Golden baseline

This test:
1. Runs _phase_update_sheet() to update the Listings sheet
2. Reads both Listings and Golden sheets
3. Compares them column by column
4. Reports any differences
"""

import argparse
import sys

from config import get_config
from src.sheets import SheetsClient
from src.user_config import load_user_config
from src.weekly_pipeline import WeeklyPipeline


def read_sheet(sheet_id: str, credentials_path: str, sheet_name: str) -> list:
    """Read all rows from a sheet."""
    client = SheetsClient(sheet_id, credentials_path, sheet_name)
    return client.read_all()


def refresh_golden(sheet_id: str, credentials_path: str) -> int:
    """Copy current Listings data to Golden sheet as new baseline.

    Returns number of rows copied.
    """
    listings_client = SheetsClient(sheet_id, credentials_path, "Listings")
    golden_client = SheetsClient(sheet_id, credentials_path, "Golden")

    # Read raw data (headers + rows) from Listings
    raw = listings_client._reader.read_all_raw()
    if not raw:
        print("No data in Listings sheet to copy.")
        return 0

    # Clear Golden and write Listings data
    golden_client._writer.update_headers(raw[0])
    if len(raw) > 1:
        golden_client._writer.clear_data()
        golden_client._writer.write_data_rows(raw[0], raw[1:])

    return len(raw) - 1  # data rows (excluding header)


def check_hyperlinks(sheet_id: str, credentials_path: str, sheet_name: str) -> dict:
    """Check that expected columns contain HYPERLINK formulas.

    Returns dict with 'passed' bool and 'issues' list.
    """
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds = service_account.Credentials.from_service_account_file(
        credentials_path,
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"],
    )
    service = build("sheets", "v4", credentials=creds)

    # Read formulas (not displayed values)
    result = (
        service.spreadsheets()
        .values()
        .get(
            spreadsheetId=sheet_id,
            range=f"'{sheet_name}'!A1:AZ10",  # Check first few rows
            valueRenderOption="FORMULA",
        )
        .execute()
    )

    rows = result.get("values", [])
    if len(rows) < 2:
        return {"passed": True, "issues": []}

    headers = rows[0]
    # Columns that should contain HYPERLINK formulas
    hyperlink_cols = ["Address", "Work", "Oakdale", "Alex", "Images"]

    issues = []
    for col in hyperlink_cols:
        if col not in headers:
            continue
        idx = headers.index(col)

        # Check a few data rows
        for row_num, row in enumerate(rows[1:5], start=2):
            if idx >= len(row):
                continue
            val = row[idx]
            # Empty is OK, but non-empty should be a HYPERLINK formula
            if val and not val.startswith("=HYPERLINK("):
                issues.append(
                    f"Row {row_num}, {col}: expected HYPERLINK formula, got: {val[:50]}"
                )

    return {"passed": len(issues) == 0, "issues": issues}


def _is_date_status(val: str) -> bool:
    """Check if value is a date-based status like 'Jan 20'."""
    import re

    return bool(
        re.match(r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}$", val)
    )


def _statuses_equivalent(l_val: str, g_val: str) -> bool:
    """Check if two status values are equivalent.

    Date-based statuses are considered equivalent even if dates differ.
    Special statuses (AVAILABLE, UNAVAILABLE, FEATURED, etc.) must match exactly.
    """
    # Both are date-based statuses - consider equivalent
    if _is_date_status(l_val) and _is_date_status(g_val):
        return True
    # Otherwise must match exactly
    return l_val == g_val


def compare_rows(listings_rows: list, golden_rows: list) -> dict:
    """Compare Listings rows to Golden rows.

    Returns dict with comparison stats.
    """
    # Index by URL for comparison
    listings_by_url = {r.get("URL", ""): r for r in listings_rows if r.get("URL")}
    golden_by_url = {r.get("URL", ""): r for r in golden_rows if r.get("URL")}

    stats = {
        "listings_count": len(listings_rows),
        "golden_count": len(golden_rows),
        "common_urls": 0,
        "only_in_listings": [],
        "only_in_golden": [],
        "column_diffs": {},  # column -> list of (url, listings_val, golden_val)
        "columns_checked": set(),
    }

    # Find common and unique URLs
    listings_urls = set(listings_by_url.keys())
    golden_urls = set(golden_by_url.keys())

    common = listings_urls & golden_urls
    stats["common_urls"] = len(common)
    stats["only_in_listings"] = list(listings_urls - golden_urls)[:10]  # First 10
    stats["only_in_golden"] = list(golden_urls - listings_urls)[:10]

    # Compare columns for common URLs
    # Skip columns that are expected to differ (user-editable or date-dependent)
    skip_columns = {
        "Rating",
        "State",
        "First",
        "Last",
        "Days",
    }  # User-editable or time-dependent

    if common:
        # Get all columns from first row
        sample_listing = listings_by_url[next(iter(common))]
        sample_golden = golden_by_url[next(iter(common))]
        all_columns = set(sample_listing.keys()) | set(sample_golden.keys())
        stats["columns_checked"] = all_columns - skip_columns

        for col in stats["columns_checked"]:
            diffs = []
            for url in common:
                l_val = str(listings_by_url[url].get(col, "") or "")
                g_val = str(golden_by_url[url].get(col, "") or "")

                # Normalize for comparison (strip whitespace, handle numeric)
                l_norm = l_val.strip()
                g_norm = g_val.strip()

                # Special handling for Status column - date-based statuses are equivalent
                if col == "Status" and _statuses_equivalent(l_norm, g_norm):
                    continue

                # For numeric columns, compare as floats if possible
                try:
                    if l_norm and g_norm:
                        l_num = float(l_norm)
                        g_num = float(g_norm)
                        if abs(l_num - g_num) < 0.01:
                            continue
                except ValueError:
                    pass

                if l_norm != g_norm:
                    diffs.append((url[:50], l_val[:30], g_val[:30]))

            if diffs:
                stats["column_diffs"][col] = diffs

    return stats


def print_report(stats: dict):
    """Print comparison report."""
    print("=" * 70)
    print("GOLDEN COMPARISON REPORT")
    print("=" * 70)
    print()

    print(f"Listings sheet: {stats['listings_count']} rows")
    print(f"Golden sheet:   {stats['golden_count']} rows")
    print(f"Common URLs:    {stats['common_urls']}")
    print()

    if stats["only_in_listings"]:
        print(f"URLs only in Listings ({len(stats['only_in_listings'])} shown):")
        for url in stats["only_in_listings"][:5]:
            print(f"  - {url[:60]}")
        print()

    if stats["only_in_golden"]:
        print(f"URLs only in Golden ({len(stats['only_in_golden'])} shown):")
        for url in stats["only_in_golden"][:5]:
            print(f"  - {url[:60]}")
        print()

    if stats["column_diffs"]:
        print("COLUMN DIFFERENCES:")
        print("-" * 70)

        # Sort by number of differences
        sorted_cols = sorted(
            stats["column_diffs"].items(), key=lambda x: len(x[1]), reverse=True
        )

        for col, diffs in sorted_cols:
            pct = 100 * len(diffs) / stats["common_urls"] if stats["common_urls"] else 0
            print(f"\n{col}: {len(diffs)} differences ({pct:.1f}%)")

            # Show first 3 examples
            for url, l_val, g_val in diffs[:3]:
                print(f"  {url}...")
                print(f"    Listings: {l_val!r}")
                print(f"    Golden:   {g_val!r}")
    else:
        print("NO DIFFERENCES FOUND!")

    print()
    print("=" * 70)

    # Return pass/fail
    # Allow some tolerance - if >95% match on critical columns, pass
    # Exclude date columns (First, Last, Days) since they depend on when data was collected
    critical_cols = {
        "Score",
        "Dog",
        "Cmte",
        "Size",
        "Status",
        "$",
        "Eff$",
        "Look",
        "Value",
        "Quiet",
    }
    critical_failures = []

    for col in critical_cols:
        if col in stats["column_diffs"]:
            diff_pct = 100 * len(stats["column_diffs"][col]) / stats["common_urls"]
            if diff_pct > 5:  # More than 5% different
                critical_failures.append((col, diff_pct))

    if critical_failures:
        print("CRITICAL COLUMN FAILURES (>5% different):")
        for col, pct in critical_failures:
            print(f"  - {col}: {pct:.1f}% different")
        return False

    print("PASS: Critical columns within tolerance")
    return True


def main(user_id: str = "dana", do_refresh: bool = False):
    print(f"1. Updating Listings sheet for {user_id}...")
    pipeline = WeeklyPipeline(user_id=user_id, test_mode=True)
    pipeline._phase_update_sheet()
    print("   Done.")
    print()

    config = get_config()
    user_config = load_user_config(user_id)
    sheet_id = user_config.sheet_id or config.sheet_id

    if do_refresh:
        print("2. Refreshing Golden baseline from Listings...")
        count = refresh_golden(sheet_id, config.google_credentials_path)
        print(f"   Copied {count} rows to Golden sheet.")
        print()
        print("Golden baseline updated. Re-run without --refresh-golden to compare.")
        return 0

    print("2. Reading sheets...")
    listings_rows = read_sheet(sheet_id, config.google_credentials_path, "Listings")
    golden_rows = read_sheet(sheet_id, config.google_credentials_path, "Golden")

    print(f"   Listings: {len(listings_rows)} rows")
    print(f"   Golden: {len(golden_rows)} rows")
    print()

    # Handle new data case - no golden baseline yet
    if not golden_rows:
        print("=" * 70)
        print("NO GOLDEN BASELINE - First run or new data")
        print("=" * 70)
        print()
        print(f"Listings sheet has {len(listings_rows)} rows.")
        print()
        if listings_rows:
            print("Sample columns:", list(listings_rows[0].keys())[:10])
            print()
            print("Run with --refresh-golden to establish baseline.")
        print()
        print("SKIPPED: No golden baseline to compare against")
        return 0  # Not a failure, just no baseline yet

    print("3. Checking hyperlinks...")
    hyperlink_result = check_hyperlinks(
        sheet_id, config.google_credentials_path, "Listings"
    )
    if hyperlink_result["passed"]:
        print("   HYPERLINK formulas: OK")
    else:
        print("   HYPERLINK formulas: FAILED")
        for issue in hyperlink_result["issues"][:5]:
            print(f"     - {issue}")
    print()

    print("4. Comparing values...")
    stats = compare_rows(listings_rows, golden_rows)
    print()

    passed = print_report(stats)

    # Fail if hyperlinks are missing
    if not hyperlink_result["passed"]:
        print()
        print("FAIL: Missing HYPERLINK formulas in Listings sheet")
        return 1

    return 0 if passed else 1


def test_golden_comparison():
    """Pytest wrapper for golden comparison.

    Skips if credentials file is missing (CI environment).
    """
    import os

    import pytest

    credentials_path = "google_sheets_credentials.json"
    if not os.path.exists(credentials_path):
        pytest.skip("No credentials file - skipping in CI")

    result = main()
    assert result == 0, "Golden comparison failed - see output above"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compare Listings to Golden sheet")
    parser.add_argument("--user", default="dana", help="User to run comparison for")
    parser.add_argument(
        "--refresh-golden",
        action="store_true",
        help="Copy current Listings to Golden as new baseline",
    )
    args = parser.parse_args()
    sys.exit(main(args.user, do_refresh=args.refresh_golden))
