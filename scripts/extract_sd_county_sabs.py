#!/usr/bin/env python3
"""Extract the San Diego-county subset of NCES SABS 2015-16 to a GeoPackage.

Inputs:
  - Raw NCES SABS shapefile (statewide or national; this script
    filters by CA + SD-county districts):
        `.school_data_cache/boundary/SABS_1516/SABS_1516.shp`
  - CDE pubschls.txt (for NCES LEAID → district name crosswalk):
        `.school_data_cache/pubschls.txt`

Output:
        `.school_data_cache/boundary/sd_county_sabs.gpkg`  (~5 MB)

The output is what `src/scoring/schools/boundary.py::_load_boundaries`
reads. NCES discontinued the SABS program after the 2015-16 release,
so this script is rarely needed in steady state — but it's the canon
extraction procedure if NCES republishes someday, or if the operator's
working copy of the GPKG ever gets corrupted.

The procedure is intentionally idempotent: each run re-derives the
output from raw inputs without consulting the existing GPKG.

Crosswalk strategy: SABS uses 7-digit NCES LEAID (state-prefix +
5-digit LEA). CDE pubschls carries that same NCESDist field for
every school. We collect all NCESDist values where `County='San Diego'`,
then filter SABS by `leaid in that set`. Then we add `district_name`
(from pubschls' District field) and `level_name` derived from the
SABS `level` column (1=elem, 2=mid, 3=high, other=combined).

Run:
    python scripts/extract_sd_county_sabs.py
    python scripts/extract_sd_county_sabs.py --dry-run

Plan reference:
    docs/plans/2026-05-17-school-scoring-complete-sd-coverage.md §B
    docs/runbooks/school_data_annual_refresh.md §1.5 (SABS)
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from pathlib import Path

# Make src/ importable when run from repo root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DEFAULT_SABS_SHAPEFILE = Path(".school_data_cache/boundary/SABS_1516/SABS_1516.shp")
DEFAULT_PUBSCHLS_TXT = Path(".school_data_cache/pubschls.txt")
DEFAULT_OUTPUT = Path(".school_data_cache/boundary/sd_county_sabs.gpkg")

# SABS `level` field values per NCES SABS 2015-16 codebook:
#   1 = primary  (elementary)
#   2 = middle
#   3 = high
#   anything else = combined / other
_LEVEL_NAME_BY_CODE: dict[str, str] = {
    "1": "elementary",
    "2": "middle",
    "3": "high",
}

logger = logging.getLogger("extract_sd_county_sabs")


def collect_sd_county_districts(pubschls_path: Path) -> dict[str, str]:
    """Return {nces_district_id: cde_district_name} for SD county schools.

    Walks pubschls.txt once. The County field is the canonical filter;
    NCESDist is the 7-digit LEAID that joins to SABS.

    Skips rows where NCESDist or District is blank OR carries the
    pubschls 'No Data' sentinel — CDE uses that literal string for
    schools whose NCESDist isn't on file (typically SBE-authorized
    charters that aren't NCES-registered). Filtering them out keeps
    the returned crosswalk numerically clean.
    """
    out: dict[str, str] = {}
    with open(pubschls_path, encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            if row.get("County") != "San Diego":
                continue
            nces = (row.get("NCESDist") or "").strip()
            district = (row.get("District") or "").strip()
            if not nces or not district:
                continue
            if nces == "No Data" or district == "No Data":
                continue
            out.setdefault(nces, district)
    return out


def extract(
    sabs_shapefile: Path,
    pubschls_path: Path,
    output: Path,
) -> int:
    """Extract SD-county SABS subset and write the GeoPackage.

    Returns the row count of the output frame.
    """
    import geopandas as gpd

    if not sabs_shapefile.exists():
        raise FileNotFoundError(
            f"SABS shapefile missing at {sabs_shapefile}. Download the "
            f"NCES SABS 2015-16 release and extract its SABS_1516.shp "
            f"(plus sidecar files) under `.school_data_cache/boundary/"
            f"SABS_1516/`. NCES URL when re-released: "
            f"https://nces.ed.gov/programs/edge/SABS"
        )
    if not pubschls_path.exists():
        raise FileNotFoundError(
            f"pubschls.txt missing at {pubschls_path}. See "
            f"docs/runbooks/school_data_annual_refresh.md §1.4."
        )

    sd_districts = collect_sd_county_districts(pubschls_path)
    if not sd_districts:
        raise RuntimeError(
            f"No San Diego county districts found in {pubschls_path}. "
            f"Confirm the file isn't an empty / mis-downloaded copy."
        )
    logger.info("Crosswalk: %d SD-county NCES districts from pubschls", len(sd_districts))

    logger.info("Loading SABS shapefile %s ...", sabs_shapefile)
    gdf = gpd.read_file(sabs_shapefile)
    logger.info("  loaded %d polygons (statewide / national)", len(gdf))

    leaid_set = set(sd_districts.keys())
    gdf_sd = gdf[gdf["leaid"].isin(leaid_set)].copy()
    logger.info("  filtered to %d SD-county polygons", len(gdf_sd))
    if len(gdf_sd) == 0:
        raise RuntimeError(
            "Zero polygons matched after SD-county leaid filter. The "
            "SABS shapefile's `leaid` column may be misnamed in this "
            "release — confirm column names: %s" % list(gdf.columns)
        )

    # Derive readable columns. SABS's raw "level" field is 1/2/3/etc;
    # we expose human-readable strings the boundary loader keys on.
    gdf_sd["level_name"] = (
        gdf_sd["level"].astype(str).map(_LEVEL_NAME_BY_CODE).fillna("other")
    )
    gdf_sd["district_name"] = gdf_sd["leaid"].map(sd_districts)

    # Reproject to WGS84 so lat/lon point queries work directly.
    if gdf_sd.crs is None or gdf_sd.crs.to_epsg() != 4326:
        logger.info("  reprojecting from %s to EPSG:4326", gdf_sd.crs)
        gdf_sd = gdf_sd.to_crs(epsg=4326)

    output.parent.mkdir(parents=True, exist_ok=True)
    gdf_sd.to_file(output, driver="GPKG")
    logger.info("Wrote %s (%d rows)", output, len(gdf_sd))
    return len(gdf_sd)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sabs", type=Path, default=DEFAULT_SABS_SHAPEFILE,
        help="path to SABS_1516.shp",
    )
    parser.add_argument(
        "--pubschls", type=Path, default=DEFAULT_PUBSCHLS_TXT,
        help="path to pubschls.txt",
    )
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_OUTPUT,
        help="output GeoPackage path",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="don't write the output; just log what would happen",
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    if args.dry_run:
        # Dry-run does the pubschls crosswalk and reports counts but
        # doesn't load the (large) SABS shapefile.
        sd_districts = collect_sd_county_districts(args.pubschls)
        logger.info("DRY-RUN: would filter %d SABS districts", len(sd_districts))
        for nces, name in sorted(sd_districts.items())[:5]:
            logger.info("  e.g. %s → %s", nces, name)
        return 0

    extract(args.sabs, args.pubschls, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
