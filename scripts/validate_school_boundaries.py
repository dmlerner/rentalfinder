#!/usr/bin/env python3
"""Validate SABS-based school assignment against MLS-claimed schools.

Compares the boundary lookup for every listing (with lat/lon + raw_json
containing resoFacts.elementarySchool / middleOrJuniorSchool / highSchool)
against the MLS agent's claim. Reports per-level + per-district accuracy.

Caveat: MLS data is itself noisy — listing agents pick from a dropdown
that may not match current boundaries, and some districts have choice/
magnet options (San Dieguito HS Academy, Canyon Crest Academy) that
agents list instead of the boundary-assigned school. A disagreement
isn't necessarily an SABS error.

Usage:
    python scripts/validate_school_boundaries.py
    python scripts/validate_school_boundaries.py --district "San Marcos Unified"
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

# Make src/ importable when run from repo root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.scoring.schools.boundary import assign_schools
from src.scoring.schools.name_normalizer import normalize_school_name


def _names_match(a: str | None, b: str | None) -> bool:
    """Loose match: first two tokens equal, exact normalized equality, or substring.

    Normalization is delegated to the shared `name_normalizer`. The loose-
    match logic on top (substring + first-two-tokens) is intentional and
    domain-specific to this script: MLS dropdown data is noisy ("Del Sur
    Elementary" vs "Del Sur ES" vs "Del Sur Elementary School"), and
    listing agents sometimes pick a partial label that the normalizer's
    suffix-stripping doesn't recover from. Substring + token-prefix
    bridges that gap without false-positiving across districts (since
    school names rarely share a leading two-word prefix).
    """
    if not a or not b:
        return False
    na = normalize_school_name(a)
    nb = normalize_school_name(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    at = na.split()
    bt = nb.split()
    return at[:2] == bt[:2]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="listings.db")
    p.add_argument("--district", help="filter to one district name")
    p.add_argument("--verbose", action="store_true",
                   help="dump every disagreement")
    args = p.parse_args()

    conn = sqlite3.connect(args.db)
    rows = conn.execute("""
        SELECT listing_id, address, zip_code, latitude, longitude, raw_json
        FROM listings
        WHERE raw_json IS NOT NULL
          AND latitude IS NOT NULL AND longitude IS NOT NULL
    """).fetchall()

    stats: dict = {
        "elementary": {"have": 0, "agree": 0, "disagree": []},
        "middle":     {"have": 0, "agree": 0, "disagree": []},
        "high":       {"have": 0, "agree": 0, "disagree": []},
    }
    by_district: dict = defaultdict(
        lambda: {"elementary": [0, 0], "middle": [0, 0], "high": [0, 0]}
    )

    for lid, addr, zc, lat, lon, raw in rows:
        try:
            d = json.loads(raw)
        except json.JSONDecodeError:
            continue
        reso = d.get("resoFacts", {}) or {}
        mls = {
            "elementary": reso.get("elementarySchool"),
            "middle":     reso.get("middleOrJuniorSchool"),
            "high":       reso.get("highSchool"),
        }
        if not any(mls.values()):
            continue
        try:
            boundary = assign_schools(lat, lon)
        except Exception:
            continue
        for level in ("elementary", "middle", "high"):
            m = mls[level]
            b = boundary[level]
            if not m or b.confidence != "high":
                continue
            d_name = b.district_name or "?"
            if args.district and d_name != args.district:
                continue
            stats[level]["have"] += 1
            by_district[d_name][level][0] += 1  # total
            if _names_match(m, b.school_name):
                stats[level]["agree"] += 1
                by_district[d_name][level][1] += 1
            else:
                stats[level]["disagree"].append((zc, addr, m, b.school_name, d_name))

    # Report
    print("=" * 70)
    print("Boundary-vs-MLS school-assignment accuracy")
    print("=" * 70)
    for level, st in stats.items():
        if st["have"] == 0:
            print(f"  {level:11s}  (no MLS data)")
            continue
        pct = 100.0 * st["agree"] / st["have"]
        print(f"  {level:11s}  {st['agree']:>4d}/{st['have']:>4d}  ({pct:5.1f}%)")

    print("\nBy district:")
    print(f"  {'District':38s} {'E':>9s} {'M':>9s} {'H':>9s}")
    for d, levels in sorted(by_district.items(),
                            key=lambda x: -(x[1]["high"][0] + x[1]["middle"][0])):
        def cell(level: str) -> str:
            n, agree = levels[level]
            if n == 0:
                return f"{'-':>9s}"
            return f"{agree:>2d}/{n:<2d}({100*agree//n:>2d}%)"
        print(f"  {d[:36]:38s} {cell('elementary')} {cell('middle')} {cell('high')}")

    # Disagreements
    if args.verbose or any(stats[l]["disagree"] for l in stats):
        print("\nSample disagreements (each level, up to 8):")
        for level in ("elementary", "middle", "high"):
            for zc, addr, m, b, d in stats[level]["disagree"][:8 if not args.verbose else 999]:
                print(f"  {level[:3]} {zc} {addr[:40]:42s} "
                      f"MLS={m!r:30s} BOUND={b!r:30s} ({d})")


if __name__ == "__main__":
    main()
