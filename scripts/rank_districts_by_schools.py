#!/usr/bin/env python3
"""Rank San Diego County school districts by academic outcomes.

Helps pick search areas: a district that ranks high on CAASPP proficiency
(All Students, All Grades) is a good candidate to search for housing.
Pure offline, zero API spend.

Usage:
    python scripts/rank_districts_by_schools.py
    python scripts/rank_districts_by_schools.py --min-schools 3
    python scripts/rank_districts_by_schools.py --csv districts.csv

Score per school = (ELA% + Math%) / 2 from CAASPP "Met or Above" (academic
outcome — no equity-gap weighting). District score = N-tested-weighted
average across schools.
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

CAASPP_ZIP = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")

COL_DISTRICT_NAME = 2
COL_SCHOOL_NAME = 4
COL_TEST_ID = 9
COL_GROUP_ID = 10
COL_GRADE = 11
COL_PCT_MET_OR_ABOVE = 20
COL_N_TESTED = 14

ALL_STUDENTS = "1"
ALL_GRADES = "13"


@dataclass
class SchoolScore:
    school_name: str
    ela_pct: float | None = None
    math_pct: float | None = None
    n_tested: int = 0


@dataclass
class DistrictAgg:
    district: str
    schools: dict[str, SchoolScore] = field(default_factory=dict)

    def stats(self) -> dict:
        rows = [s for s in self.schools.values() if s.ela_pct is not None or s.math_pct is not None]
        if not rows:
            return {"district": self.district, "n_schools": 0, "weighted_score": None,
                    "mean_score": None, "n_tested": 0}
        total_n = 0
        total_weighted = 0.0
        per_school_scores: list[float] = []
        for s in rows:
            if s.ela_pct is not None and s.math_pct is not None:
                avg = (s.ela_pct + s.math_pct) / 2.0
            elif s.ela_pct is not None:
                avg = s.ela_pct
            elif s.math_pct is not None:
                avg = s.math_pct
            else:
                continue
            per_school_scores.append(avg)
            total_n += s.n_tested
            total_weighted += s.n_tested * avg
        return {
            "district": self.district,
            "n_schools": len(rows),
            "weighted_score": (total_weighted / total_n) if total_n > 0 else None,
            "mean_score": sum(per_school_scores) / len(per_school_scores),
            "n_tested": total_n,
        }


def parse_caaspp_districts(zip_path: Path) -> list[DistrictAgg]:
    by_district: dict[str, DistrictAgg] = {}
    with zipfile.ZipFile(zip_path) as zf:
        with zf.open(zf.namelist()[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8", errors="replace") as f:
            f.readline()  # header
            for line in f:
                parts = line.rstrip("\n").split("^")
                if len(parts) <= COL_PCT_MET_OR_ABOVE:
                    continue
                if parts[COL_GROUP_ID] != ALL_STUDENTS or parts[COL_GRADE] != ALL_GRADES:
                    continue
                school_name = parts[COL_SCHOOL_NAME].strip()
                if not school_name:
                    continue
                district = parts[COL_DISTRICT_NAME].strip()
                if not district:
                    continue
                pct_str = parts[COL_PCT_MET_OR_ABOVE]
                if pct_str in ("", "*"):
                    continue
                try:
                    pct = float(pct_str)
                except ValueError:
                    continue
                try:
                    n = int(parts[COL_N_TESTED]) if parts[COL_N_TESTED] not in ("", "*") else 0
                except ValueError:
                    n = 0

                agg = by_district.setdefault(district, DistrictAgg(district=district))
                school = agg.schools.setdefault(school_name, SchoolScore(school_name=school_name))
                if parts[COL_TEST_ID] == "1":
                    school.ela_pct = pct
                    school.n_tested = max(school.n_tested, n)
                elif parts[COL_TEST_ID] == "2":
                    school.math_pct = pct
                    school.n_tested = max(school.n_tested, n)

    return list(by_district.values())


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--zip", type=Path, default=CAASPP_ZIP)
    p.add_argument("--min-schools", type=int, default=2,
                   help="Filter out districts with fewer than this many tested schools")
    p.add_argument("--top", type=int, default=40)
    p.add_argument("--csv", type=Path, default=None)
    args = p.parse_args()

    if not args.zip.exists():
        print(f"ERROR: CAASPP zip not found: {args.zip}")
        return 1

    districts = parse_caaspp_districts(args.zip)
    rows = [d.stats() for d in districts]
    rows = [r for r in rows if r["weighted_score"] is not None and r["n_schools"] >= args.min_schools]
    rows.sort(key=lambda r: r["weighted_score"] or 0, reverse=True)

    print(f"\n=== SD County districts ranked by CAASPP proficiency (Met-or-Above, ELA+Math/2) ===")
    print(f"min schools per district: {args.min_schools}\n")
    print(f"{'rank':>4}  {'wtd':>5}  {'mean':>5}  {'#sch':>4}  {'#tested':>7}  district")
    print("-" * 90)
    for i, r in enumerate(rows[: args.top], 1):
        wtd = r["weighted_score"]
        mean = r["mean_score"]
        print(
            f"{i:>4}  {wtd:5.1f}  {mean:5.1f}  {r['n_schools']:>4}  {r['n_tested']:>7}  {r['district']}"
        )

    if args.csv:
        with open(args.csv, "w", newline="") as f:
            w = csv.DictWriter(
                f, fieldnames=["district", "weighted_score", "mean_score", "n_schools", "n_tested"]
            )
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print(f"\nWrote {len(rows)} districts to {args.csv}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
