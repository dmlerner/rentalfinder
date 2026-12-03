#!/usr/bin/env python3
"""Download San Diego County ACS demographics by census tract.

Downloads Table B03002 (Hispanic or Latino Origin by Race) from
ACS 5-Year Estimates for all census tracts in San Diego County.
"""

import csv
from pathlib import Path

import requests

# San Diego County FIPS: State 06, County 073
STATE_FIPS = "06"
COUNTY_FIPS = "073"

# ACS 5-Year API endpoint (2019-2023 data)
ACS_URL = "https://api.census.gov/data/2023/acs/acs5"

# B03002: Hispanic or Latino Origin by Race
VARIABLES = [
    "NAME",
    "B03002_001E",  # Total
    "B03002_003E",  # White (non-Hispanic)
    "B03002_004E",  # Black (non-Hispanic)
    "B03002_006E",  # Asian (non-Hispanic)
    "B03002_012E",  # Hispanic/Latino
]


def download_demographics():
    """Download demographics for all San Diego County census tracts."""
    params = {
        "get": ",".join(VARIABLES),
        "for": "tract:*",
        "in": f"state:{STATE_FIPS} county:{COUNTY_FIPS}",
    }

    print("Downloading ACS data for San Diego County tracts...")
    response = requests.get(ACS_URL, params=params)
    response.raise_for_status()

    data = response.json()
    headers = data[0]
    rows = data[1:]

    print(f"Downloaded {len(rows)} census tracts")

    # Build output with computed percentages
    output_dir = Path(__file__).parent.parent / "data" / "census"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "san_diego_demographics.csv"

    with open(output_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "geoid",
            "name",
            "total_pop",
            "white_pct",
            "black_pct",
            "asian_pct",
            "hispanic_pct",
        ])

        for row in rows:
            row_dict = dict(zip(headers, row))

            # Build GEOID: state + county + tract
            state = row_dict.get("state", "")
            county = row_dict.get("county", "")
            tract = row_dict.get("tract", "")
            geoid = f"{state}{county}{tract}"

            name = row_dict.get("NAME", "")
            total = int(row_dict.get("B03002_001E") or 0)
            white = int(row_dict.get("B03002_003E") or 0)
            black = int(row_dict.get("B03002_004E") or 0)
            asian = int(row_dict.get("B03002_006E") or 0)
            hispanic = int(row_dict.get("B03002_012E") or 0)

            if total > 0:
                white_pct = round(100 * white / total, 1)
                black_pct = round(100 * black / total, 1)
                asian_pct = round(100 * asian / total, 1)
                hispanic_pct = round(100 * hispanic / total, 1)
            else:
                white_pct = black_pct = asian_pct = hispanic_pct = 0.0

            writer.writerow([
                geoid,
                name,
                total,
                white_pct,
                black_pct,
                asian_pct,
                hispanic_pct,
            ])

    print(f"Saved to {output_path}")
    return output_path


if __name__ == "__main__":
    download_demographics()
