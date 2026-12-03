#!/usr/bin/env python3
"""POC school scorer over already-cached Apify listings.

Pure offline. Zero new API spend. Reads .apify_cache/listings/*.json,
extracts the assignedSchools/schools field (GreatSchools-derived), and
computes a per-listing academic-quality score.

Optionally enriches each school with CAASPP (Smarter Balanced) proficiency
% from .school_data_cache/sb_ca2024_all_37_csv_v1.zip — academic outcomes
only, no equity-gap weighting.

Usage:
    python scripts/poc_school_scorer.py
    python scripts/poc_school_scorer.py --top 50
    python scripts/poc_school_scorer.py --no-caaspp     # GreatSchools rating only
    python scripts/poc_school_scorer.py --csv out.csv

Scoring (academic outcomes only):

    school_score = 100 * (
        0.50 * HS_score_norm +
        0.25 * MS_score_norm +
        0.15 * ES_score_norm +
        0.10 * charter_bonus
    )

    per-school score_norm in [0, 1] is:
      - if CAASPP available:  0.5 * (greatschools / 10) + 0.5 * (caaspp_pct / 100)
      - else:                 greatschools / 10

Charter bonus = 1 if any nearby Public Charter school is present, else 0.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

# Make `src` importable when running from project root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.scoring.caaspp_loader import load_caaspp, lookup_school, proficiency_score

LEVEL_WEIGHTS = {"high": 0.50, "middle": 0.25, "elementary": 0.15}
CHARTER_BONUS_WEIGHT = 0.10


@dataclass
class SchoolEntry:
    name: str
    level: str  # "elementary", "middle", "high"
    rating: int | None  # GreatSchools 1-10
    school_type: str  # "public", "private", "charter"
    distance: float | None  # miles
    caaspp_pct: float | None = None  # 0-100, ELA+Math averaged


@dataclass
class ListingScore:
    listing_id: str
    address: str
    city: str
    zipcode: str
    price: int | None
    schools: list[SchoolEntry] = field(default_factory=list)
    score: float = 0.0
    breakdown: dict = field(default_factory=dict)


def _norm_level(level: str | None) -> str | None:
    if not level:
        return None
    s = level.strip().lower()
    if s in ("elementary", "middle", "high"):
        return s
    return None


def _norm_type(school_type: str | None) -> str:
    if not school_type:
        return "unknown"
    return school_type.strip().lower()


def _extract_schools(listing: dict, caaspp: dict | None) -> list[SchoolEntry]:
    raw = listing.get("schools") or listing.get("assignedSchools") or []
    out: list[SchoolEntry] = []
    for s in raw:
        level = _norm_level(s.get("level"))
        if level is None:
            continue
        name = s.get("name") or ""
        caaspp_pct = None
        if caaspp:
            rec = lookup_school(caaspp, name)
            if rec:
                caaspp_pct = proficiency_score(rec)
        out.append(
            SchoolEntry(
                name=name,
                level=level,
                rating=s.get("rating"),
                school_type=_norm_type(s.get("type")),
                distance=s.get("distance"),
                caaspp_pct=caaspp_pct,
            )
        )
    return out


def _school_score_norm(entry: SchoolEntry) -> float | None:
    """Return per-school score in [0, 1], or None if no signal."""
    gs_norm = entry.rating / 10.0 if entry.rating is not None else None
    cs_norm = entry.caaspp_pct / 100.0 if entry.caaspp_pct is not None else None
    if gs_norm is None and cs_norm is None:
        return None
    if gs_norm is None:
        return cs_norm
    if cs_norm is None:
        return gs_norm
    return 0.5 * gs_norm + 0.5 * cs_norm


def _best_for_level(schools: list[SchoolEntry], level: str) -> SchoolEntry | None:
    """Pick the closest assigned school for the level."""
    candidates = [s for s in schools if s.level == level]
    if not candidates:
        return None
    candidates.sort(key=lambda s: s.distance if s.distance is not None else 9999)
    return candidates[0]


def _score_listing(schools: list[SchoolEntry]) -> tuple[float, dict]:
    breakdown: dict = {}
    weighted = 0.0
    for level, weight in LEVEL_WEIGHTS.items():
        entry = _best_for_level(schools, level)
        if entry is None:
            breakdown[level] = None
            continue
        norm = _school_score_norm(entry)
        breakdown[level] = {
            "name": entry.name,
            "gs": entry.rating,
            "caaspp": round(entry.caaspp_pct, 1) if entry.caaspp_pct is not None else None,
            "norm": round(norm, 3) if norm is not None else None,
        }
        if norm is not None:
            weighted += weight * norm
    has_charter = any(s.school_type == "charter" for s in schools)
    breakdown["charter_nearby"] = has_charter
    if has_charter:
        weighted += CHARTER_BONUS_WEIGHT
    return round(100.0 * weighted, 1), breakdown


def _read_listing_file(path: Path) -> dict | None:
    try:
        with open(path) as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    return data.get("listing", data)


def score_all(listings_dir: Path, caaspp: dict | None) -> list[ListingScore]:
    results: list[ListingScore] = []
    seen_ids: set[str] = set()
    for path in sorted(listings_dir.glob("*.json")):
        listing = _read_listing_file(path)
        if not listing:
            continue
        zpid = str(listing.get("zpid") or listing.get("id") or path.stem)
        if zpid in seen_ids:
            continue
        seen_ids.add(zpid)
        schools = _extract_schools(listing, caaspp)
        if not schools:
            continue
        score, breakdown = _score_listing(schools)
        addr = listing.get("streetAddress") or (listing.get("address") or {}).get(
            "streetAddress", ""
        )
        city = listing.get("city") or (listing.get("address") or {}).get("city", "")
        zipcode = str(listing.get("zipcode") or "")
        results.append(
            ListingScore(
                listing_id=zpid,
                address=addr,
                city=city,
                zipcode=zipcode,
                price=listing.get("price"),
                schools=schools,
                score=score,
                breakdown=breakdown,
            )
        )
    results.sort(key=lambda r: r.score, reverse=True)
    return results


def _fmt_level(b: dict | None) -> str:
    if b is None or not isinstance(b, dict):
        return "  -/-"
    gs = b.get("gs")
    cs = b.get("caaspp")
    gs_s = str(gs) if gs is not None else "-"
    cs_s = f"{cs:.0f}" if cs is not None else "-"
    return f"{gs_s:>2}/{cs_s:>3}"


def print_summary(results: list[ListingScore], top: int) -> None:
    if not results:
        print("No scorable listings found.")
        return
    n = len(results)
    avg = sum(r.score for r in results) / n
    by_city: dict[str, list[float]] = {}
    for r in results:
        by_city.setdefault(r.city or "?", []).append(r.score)

    print(f"\n=== POC school scorer ===")
    print(f"Listings scored: {n}   |   mean score: {avg:.1f}")
    print(f"\nTop {top} listings by school score (es / ms / hs shown as gs/caaspp%):\n")
    print(f"{'score':>6}  {'es ':>6}  {'ms ':>6}  {'hs ':>6}  ch  {'price':>10}  city                  address")
    print("-" * 120)
    for r in results[:top]:
        b = r.breakdown
        ch = "Y" if b.get("charter_nearby") else "."
        price = f"${r.price:,}" if r.price else "-"
        print(
            f"{r.score:6.1f}  "
            f"{_fmt_level(b.get('elementary'))}  "
            f"{_fmt_level(b.get('middle'))}  "
            f"{_fmt_level(b.get('high'))}  "
            f"{ch}   "
            f"{price:>10}  {(r.city or '?')[:20]:<20}  {r.address[:40]}"
        )

    print(f"\nMean score by city (n>=3):")
    city_means = sorted(
        ((c, sum(s) / len(s), len(s)) for c, s in by_city.items() if len(s) >= 3),
        key=lambda x: x[1],
        reverse=True,
    )
    for city, mean, count in city_means[:20]:
        print(f"  {mean:5.1f}  {city:<22}  (n={count})")


def write_csv(results: list[ListingScore], path: Path) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            ["score", "es_gs", "es_caaspp", "ms_gs", "ms_caaspp", "hs_gs", "hs_caaspp",
             "charter_nearby", "price", "city", "zipcode", "address", "listing_id"]
        )
        for r in results:
            b = r.breakdown
            es = b.get("elementary") or {}
            ms = b.get("middle") or {}
            hs = b.get("high") or {}
            w.writerow([
                r.score,
                es.get("gs") if isinstance(es, dict) else None,
                es.get("caaspp") if isinstance(es, dict) else None,
                ms.get("gs") if isinstance(ms, dict) else None,
                ms.get("caaspp") if isinstance(ms, dict) else None,
                hs.get("gs") if isinstance(hs, dict) else None,
                hs.get("caaspp") if isinstance(hs, dict) else None,
                b.get("charter_nearby"), r.price, r.city, r.zipcode,
                r.address, r.listing_id,
            ])
    print(f"\nWrote {len(results)} rows to {path}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--listings-dir", type=Path, default=Path(".apify_cache/listings"))
    p.add_argument("--top", type=int, default=20)
    p.add_argument("--csv", type=Path, default=None)
    p.add_argument("--no-caaspp", action="store_true",
                   help="Skip CAASPP enrichment, use GreatSchools rating only")
    p.add_argument("--caaspp-zip", type=Path,
                   default=Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip"))
    args = p.parse_args()

    if not args.listings_dir.exists():
        print(f"ERROR: listings dir not found: {args.listings_dir}")
        return 1

    caaspp = None
    if not args.no_caaspp:
        if args.caaspp_zip.exists():
            caaspp = load_caaspp(args.caaspp_zip)
            print(f"Loaded CAASPP for {len(caaspp)} schools")
        else:
            print(f"NOTE: CAASPP zip not found at {args.caaspp_zip} — using GreatSchools only")

    results = score_all(args.listings_dir, caaspp)
    print_summary(results, args.top)
    if args.csv:
        write_csv(results, args.csv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
