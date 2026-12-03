#!/usr/bin/env python3
"""Verify the post-run state of alex's pipeline.

Reads the Listings + Sales tabs, queries the DB, and reports:
  - Row counts on each tab
  - Schema confirmation (AI column present? Sales tab carries scoring cols?)
  - Coverage: how many SFH targets fully Claude-analyzed
  - Sample top/bottom rows
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path


def main():
    root = Path(__file__).parent.parent
    creds = str(root / "google_sheets_credentials.json")
    mappings = json.loads((root / "config/sheet_mappings.json").read_text())
    sheet_id = mappings["alex"]["sheet_id"]

    from src.sheets.client import SheetsClient

    def _read(tab):
        c = SheetsClient(sheet_id, creds, tab)
        return c.get_headers(use_cache=False), c.read_all()

    print("=" * 60)
    print("LISTINGS TAB")
    print("=" * 60)
    headers, rows = _read("Listings")
    print(f"Columns: {len(headers)}")
    print(f"Rows: {len(rows)}")
    assert "AI" in headers, f"AI column missing from Listings"
    print(f"✓ AI column present at index {headers.index('AI')}")
    ai_yes = sum(1 for r in rows if (r.get("AI") or "").strip() == "✓")
    ai_no = sum(1 for r in rows if (r.get("AI") or "").strip() == "")
    print(f"AI flag distribution: ✓={ai_yes}, blank={ai_no}")
    if rows:
        def _score(r):
            try: return float((r.get("Score") or "0").strip() or 0)
            except: return -1
        sorted_rows = sorted(rows, key=_score, reverse=True)
        print()
        print("Top 5 by Score:")
        for r in sorted_rows[:5]:
            print(f"  Score={r.get('Score'):>3} Look={r.get('Look'):>3} Schools={r.get('Schools'):>3} AI={r.get('AI'):>1}  ${r.get('$'):>10}  {r.get('Bed'):>2}/{r.get('Bath'):>3}  {r.get('Sqft'):>5}sf  {r.get('Address','')[:60]}")
        print()
        print("Bottom 5 by Score (non-blank only):")
        with_scores = [r for r in rows if _score(r) > 0]
        for r in sorted(with_scores, key=_score)[:5]:
            print(f"  Score={r.get('Score'):>3} Look={r.get('Look'):>3} Schools={r.get('Schools'):>3} AI={r.get('AI'):>1}  ${r.get('$'):>10}  {r.get('Bed'):>2}/{r.get('Bath'):>3}  {r.get('Sqft'):>5}sf  {r.get('Address','')[:60]}")

    print()
    print("=" * 60)
    print("SALES TAB")
    print("=" * 60)
    headers, rows = _read("Sales")
    print(f"Columns: {len(headers)}")
    print(f"Rows: {len(rows)}")
    expected_cols = {"Sold Date", "Sold Price", "$/Sqft", "Address", "Score", "Look", "Schools", "AI", "GS"}
    missing = expected_cols - set(headers)
    if missing:
        print(f"✗ MISSING columns: {missing}")
    else:
        print(f"✓ All expected columns present (Sold Date, Sold Price, $/Sqft, Look, Score, Schools, AI, GS)")
    ai_yes = sum(1 for r in rows if (r.get("AI") or "").strip() == "✓")
    ai_no = sum(1 for r in rows if (r.get("AI") or "").strip() == "")
    print(f"AI flag distribution: ✓={ai_yes}, blank={ai_no}")
    if rows:
        print()
        print("Most recent 5 sold:")
        for r in rows[:5]:
            print(f"  {r.get('Sold Date'):>10} {r.get('Sold Price'):>11} {r.get('$/Sqft'):>5}/sf  Score={r.get('Score'):>3} Schools={r.get('Schools'):>3} AI={r.get('AI'):>1}  {r.get('Address','')[:50]}")

    print()
    print("=" * 60)
    print("DB COVERAGE (alex's in-zip targets)")
    print("=" * 60)
    conn = sqlite3.connect(str(root / "listings.db"))
    cur = conn.cursor()
    zips = ",".join(f"'{z}'" for z in [
        "92130","92127","92128","92129","92064","92131","92011","92009","92010",
        "92008","92024","92007","92075","92067","92091","92014","92025","90210",
        "92027","92029","92037",
    ])
    cur.execute(f"""
        SELECT
          COUNT(*) total,
          SUM(CASE WHEN analyzed_by IN ('claude_image','claude') THEN 1 ELSE 0 END) fully_claude,
          SUM(CASE WHEN analyzed_by = 'claude_text' THEN 1 ELSE 0 END) text_mode,
          SUM(CASE WHEN analyzed_by = 'heuristic' THEN 1 ELSE 0 END) heuristic,
          SUM(CASE WHEN analyzed_by IS NULL THEN 1 ELSE 0 END) unanalyzed
        FROM listings WHERE listing_mode='buy' AND title='SINGLE_FAMILY'
          AND price <= 3000000 AND sqft BETWEEN 1500 AND 5000
          AND zip_code IN ({zips})
    """)
    cols = [d[0] for d in cur.description]
    row = cur.fetchone()
    print("SFH/sqft/price target buy (in alex's zips):")
    for k, v in zip(cols, row):
        print(f"  {k:18s} {v}")

    cur.execute("""
        SELECT
          COUNT(*) total,
          SUM(CASE WHEN analyzed_by IN ('claude_image','claude') THEN 1 ELSE 0 END) fully_claude,
          SUM(CASE WHEN analyzed_by IS NULL THEN 1 ELSE 0 END) unanalyzed
        FROM listings WHERE listing_mode='sold' AND title='SINGLE_FAMILY'
    """)
    row = cur.fetchone()
    print()
    print("SFH SOLD listings:")
    for k, v in zip([d[0] for d in cur.description], row):
        print(f"  {k:18s} {v}")


if __name__ == "__main__":
    main()
