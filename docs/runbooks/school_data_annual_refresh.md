# School-data annual refresh runbook (Φ18 / workstream K.4)

Operational procedure for keeping every school-scoring data file
current. Run end-to-end once per year (the natural cadence is
**October**, two weeks after CDE drops the prior-year CAASPP,
ACGR, and CGR research files). Run individual sections any time you
suspect a specific file is stale.

The companion CLI is `scripts/check_calibration_staleness.py` —
audit-only, exits nonzero when any calibration entry is past
`--fail-days`. Run it before *and after* a refresh pass:

```bash
source venv/bin/activate
python scripts/check_calibration_staleness.py --verbose
```

The audit covers the four calibration JSONs in
`src/scoring/schools/calibration_age.py::DEFAULT_CALIBRATION_FILES`.
The CDE source-data files don't carry per-row publish dates so they
aren't in the staleness audit — refresh them on the schedule below
without waiting for an alert.

---

## TL;DR — one-pass refresh

Estimated wall-clock: ~2 hours. ~0 minutes of compute; rest is
download + parse + a smoke run.

```bash
source venv/bin/activate

# 1. Refresh CDE source files (5 minutes total, network + disk only)
bash scripts/refresh_school_data.sh        # auto-downloads CAASPP (stable
                                           # direct URL); prints manual-
                                           # download instructions for
                                           # ACGR/CGR/pubschls (CDE serves
                                           # those via navigation pages
                                           # only — Section 1 below has
                                           # the landing-page URLs verbatim)

# 2. Re-parse caches by deleting their JSON twins (they auto-rebuild)
rm .school_data_cache/caaspp_parsed.json
rm .school_data_cache/acgr_parsed.json
rm .school_data_cache/cgr12mo23_parsed.json
rm .school_data_cache/pubschls_parsed.json
rm .school_data_cache/caaspp_multi_year.json     # if present

# 3. Refresh calibration JSONs from this year's published reports.
#    See Section 2 below — manual, per-source.

# 4. Verify
python scripts/check_calibration_staleness.py --verbose
python -m pytest tests/integration/test_top_hs_fidelity.py -q
python -m pytest tests/unit/ -q
```

---

## Section 1 — CDE source data files

Refreshed once per year (CDE releases on roughly this schedule).
Every file below is **free, public, no API key**.

### 1.1 CAASPP (Smarter Balanced) — released ~Oct of every year

The headline floor + ES-ceiling signal. The county-level zip
contains every SD school's ELA and Math scores at every grade plus
the All-Grades summary the loader keys on.

**URL pattern:**
```
https://caaspp-elpac.ets.org/caaspp/researchfiles/sb_ca{YEAR}_all_{COUNTY}_csv_v1.zip
```
- `{YEAR}` = school-year-end (`2024` = 2023-24 results, released Oct 2024)
- `{COUNTY}` = 37 for San Diego County

**Destination:** `.school_data_cache/sb_ca{YEAR}_all_37_csv_v1.zip`

**After download:**
1. Keep the prior year's zip on disk too — the multi-year trend
   loader (`src/scoring/schools/caaspp_trend.py`) needs 3 consecutive
   years. The repo currently retains `sb_ca2022_*`, `sb_ca2023_*`,
   `sb_ca2024_*`.
2. Update the default path in `src/scoring/caaspp_loader.py::load_caaspp`
   if the year is no longer the most recent on disk (search for
   `sb_ca2024_all_37_csv_v1.zip`).
3. Delete `.school_data_cache/caaspp_parsed.json` and
   `.school_data_cache/caaspp_multi_year.json` so they re-parse on
   next pipeline run. Both caches carry a `_schema_version` sentinel:
   `caaspp_loader.CACHE_SCHEMA_VERSION` is v4 (comma-stripped
   normalizer + truncated-name overrides via pubschls cross-ref +
   per-level collision keys + ELA/MATH exceeded-pct columns) and
   `caaspp_trend.CACHE_SCHEMA_VERSION` is v1 (wrapped
   `{"_schema_version":1,"by_school":{...}}` shape, added 2026-05-19
   to close the prior silent-stale-cache hole). Stale-version caches
   auto-rebuild; explicit delete is the deterministic path on
   raw-source refresh.

### 1.2 ACGR (Adjusted Cohort Graduation Rate) — released ~Jan

HS graduation + A-G completion floor signal.

**URL:** `https://www.cde.ca.gov/ds/ad/filesacgr.asp` — pick the
year-suffixed `acgrXX.txt` (e.g. `acgr24.txt` for the 2023-24
cohort). Direct download; the page hosts links per year.

**Destination:** `.school_data_cache/acgr24.txt` (rename per year).

**After download:** delete `.school_data_cache/acgr_parsed.json` so
it re-parses. `acgr_loader.CACHE_SCHEMA_VERSION` is currently v2
(code-suffixed collision keys for the San Pasqual Academy / San
Pasqual High pair); stale-version caches auto-rebuild without manual
deletion when the loader bumps the version, but explicit delete is
the deterministic path on raw-source refresh.

### 1.3 CGR (College-Going Rate) — released ~Jan

HS ceiling signal (4-year college %, UC+CSU rate, total CGR). The
file the loader keys on is the 12-month variant.

**URL:** `https://www.cde.ca.gov/ds/ad/filescgr12.asp` — pick the
year-suffixed `cgr12moXX.txt`.

**Destination:** `.school_data_cache/cgr12mo23.txt` (the active file
as of v4.1; rename per year).

**After download:** delete `.school_data_cache/cgr12mo23_parsed.json`
to force re-parse. `cgr_loader.CACHE_SCHEMA_VERSION` is currently v2
(unified normalizer + phantom-attribution guard via school_code).

### 1.4 pubschls (CDE Public Schools Directory) — released ~monthly

The CDS roster the access-set enumerator keys on. Refreshes monthly;
realistically pull once per quarter or when a new charter opens.

**URL:** `https://www.cde.ca.gov/ds/sd/sd/filespubschls.asp` —
direct download `pubschls.txt`. Tab-delimited.

**Destination:** `.school_data_cache/pubschls.txt`.

**After download:** delete `.school_data_cache/pubschls_parsed.json`.
`pubschls_loader.CACHE_SCHEMA_VERSION` is currently v5 (wrapped
`{"_schema_version": 5, "schools": {...}}` shape with "No Data"
district-aggregate placeholder filtering + EILName-first level
inference + name-suffix tiebreaker for combo-EILName schools +
SOC-aware grade-range tiebreak + per-CDS comprehensive override).
Stale-version caches auto-rebuild when the loader bumps the
version; explicit delete is the deterministic path on raw-source
refresh.

### 1.5 SABS (NCES School Attendance Boundary Survey) — frozen

NCES discontinued the SABS program after the 2015-16 release. The
file is **not** refreshed — boundary drift since 2015 is the
motivation for the Φ9 (top-HS) and Φ2 (P2) overlay workstreams.

If NCES ever republishes, or if the SD-county GeoPackage at
`.school_data_cache/boundary/sd_county_sabs.gpkg` ever gets
corrupted or deleted, regenerate it via:

```bash
# Confirm what would happen (no I/O):
python scripts/extract_sd_county_sabs.py --dry-run

# Regenerate the GPKG from the raw NCES shapefile + pubschls
# crosswalk (~10s; reads ~75k national polygons, filters to ~562
# SD county polygons, reprojects to EPSG:4326, writes ~5MB GPKG):
python scripts/extract_sd_county_sabs.py
```

Inputs the script expects:
- `.school_data_cache/boundary/SABS_1516/SABS_1516.shp` (plus the
  .dbf / .prj / .shx / .sbn / .sbx / .cpg / .shp.xml sidecars from
  the NCES SABS 2015-16 release zip).
- `.school_data_cache/pubschls.txt` (for NCES LEAID → district-name
  crosswalk; see §1.4).

The script is idempotent and reproduces the same output the boundary
loader has been keying on (562 rows, 38 districts, 4 levels). See
the script's docstring for the crosswalk strategy.

---

## Section 2 — Calibration JSONs

These are hand-curated from each district / charter's annual
published reports. Every entry carries `{p_admit, source, year,
source_published_date, confidence}` so the staleness audit can
flag aging entries.

### 2.1 `top_hs_padmit.json` (J.2 / Φ4 — when shipped)

22 top-HS focus-list schools × up to 4 tiers (T1/T2/T3/T4). Refresh
in fall when district school-choice reports drop.

**Sources (priority order per §J.2):**
1. District published school-choice / open-enrollment annual report
   (SDUHSD, Poway USD, SDUSD, Carlsbad USD publish these under CA Ed
   Code §35160.5).
2. Charter annual lottery report (CA Ed Code §47605(e)(2)(B); AB 1505
   strengthened this post-2019).
3. Authorizer oversight memo (SDCOE / SBE per-charter annual review).
4. Conservative default with `confidence='low'` and source-attempt
   log.

Update each entry's `source_published_date` to the publication date
(NOT today). The staleness audit uses that field to compute age.

### 2.2 `charter_padmit.json` (C.2 / Φ5 — when shipped)

Per-charter T4 p_admit for non-focus-list countywide charters
(~25 schools). Same sources as 2.1 with the focus-list schools
excluded.

### 2.3 `t2_padmit.json` (C.3 / Φ6 — when shipped)

Per-school T2 in-district p_admit for the full ES/MS/HS inventory
inside P1/P2/P3 districts. Drives the "CCA's true non-zoned T2
odds" calculation that v3 over-credited at the district default.

### 2.4 `magnet_padmit.json` (E / Φ16 — shipped 2026-05-18)

38 SD-county magnet programs. Refresh when SDUSD School Choice and
Sweetwater UHS / Vista USD publish updated enrollment reports.
Per-CDS entries; magnets without published acceptance data stay at
`confidence='low'` per the v4.1 §J.2 Source-3 fallback.

`p_admit` must be in [0.0, 1.0] (it's a probability). The
`MagnetEntry.__post_init__` clamp catches out-of-range values
and logs a warning at load time — a typo like `1.5` (intended
`0.15`) gets clamped to `1.0` rather than silently inflating
the envelope. Check pipeline logs after a refresh; clamp
warnings indicate operator typos that need correction.

**On refresh: bump the top-level `_curated_date` to today's ISO date.**
The staleness audit (`check_calibration_staleness.py`) uses the
file-level `_curated_date` as the synthesized `__file_level__`
entry's age signal — see `_walk_calibration_json`'s file-level
fallback. Stale `_curated_date` means the audit silently reports
old data as fresh.

### 2.5 `school_eligibility.json` (J.3 / Φ8 — shipped 2026-05-18)

Structural eligibility flags (income, first-gen, language,
audition, sibling-priority). Refresh annually — eligibility rules
change less often than p_admits, but Preuss / charter petitions
periodically update language. Check:
- Preuss UCSD eligibility page (https://preuss.ucsd.edu/admissions/)
- Each focus-list charter's annual public report
- SDUSD magnet program guide for audition-required listings

**On refresh: bump the top-level `_curated_date` to today's ISO date.**
The staleness audit uses the file-level `_curated_date` here (per-CDS
entries don't carry source_published_date fields). Same file-level
audit pattern as §2.4 / §2.6.

### 2.6 `audition_base_rates.json` (J.3 / Φ8 — shipped 2026-05-18)

Per-school audition acceptance base rate. Refresh when CoSA, SDSCPA,
or other audition magnets publish updated audition-pass data.

**On refresh: bump the top-level `_curated_date` to today's ISO date.**
Same file-level audit pattern as §2.4 — the staleness audit's
`__file_level__` synthetic entry is sourced from this field.

---

## Section 3 — Boundary overlays (Φ9 / Φ2 — when shipped)

When Φ9 lands the published top-HS boundary overlays:
- `.school_data_cache/boundary/top_hs/{district}_{hs}.geojson`
- `.school_data_cache/boundary/top_hs/_cadence.json` (per-zone
  re-validation cadence, see §J.1)

Refresh per the v4.1 cadence matrix:
- **Monthly:** Carmel Valley, Del Sur/4S Ranch, Otay Ranch
  (known-volatile)
- **Quarterly:** other P1 zones
- **Semi-annually:** P2, P3 zones
- **Annually:** P4 zones

The polite-scraper module (`scripts/lib/polite_scraper.py`, Φ0.5)
handles district-locator re-probing under the K.2 etiquette
policy: robots.txt honor + 1 req/sec + UA disclosure + exponential
backoff on 429.

---

## Section 4 — Validation pass

After every refresh:

```bash
# 1. Calibration audit — exits nonzero if any P1-relevant entry past fail_days.
python scripts/check_calibration_staleness.py --verbose

# 2. Sentinel regression test — catches any T1 zone drift, confidence
#    rollup change, or envelope-null regression.
python -m pytest tests/integration/test_top_hs_fidelity.py -v

# 3. Full unit suite — catches loader / cache-schema regressions AND
#    the curation-vs-pubschls alignment audits across all 7 curated
#    references (focus list / _T4_OVERRIDE_CDS / COMPREHENSIVE_SOC_OVERRIDE_CDS
#    / _DISTRICT_T2_PADMIT / _COUNTYWIDE_CHARTER_PADMIT / magnet_padmit /
#    audition_base_rates). A pubschls refresh that renames a curated
#    school or district fails one of these tests with a clear pointer
#    to the curated reference that needs an update.
python -m pytest tests/unit/ -q

# 4. Per-address inspector — useful after a calibration refresh to
#    confirm a specific listing's breakdown matches expectation
#    without writing to the sheet. Examples:
python scripts/inspect_school_score.py 39.296 -105.176        # SITE-N
python scripts/inspect_school_score.py 32.928 -117.198 --user alex
python scripts/inspect_school_score.py 39.296 -105.176 --no-lottery   # kill-switch sanity

# 5. Optional: re-run on-demand boundary accuracy probe per H.7.
python scripts/validate_school_boundaries.py   # if/when populated by Φ13
```

Any failure in step 2 or 3 means a data file is structurally
incompatible with the loader version on disk — bisect via git log
or check the schema-version constants to find the breaking change:

  caaspp_loader.CACHE_SCHEMA_VERSION  = 4
    (v4: wrapped + Oxford-comma normalize + truncated-name overrides)
  caaspp_trend.CACHE_SCHEMA_VERSION   = 1
    (v1: wrapped {"_schema_version":1,"by_school":{...}} shape, added
     2026-05-19 to close prior silent-stale-cache hole — pre-fix the
     multi-year trend cache served back stale records on parser-shape
     changes because the only freshness check was mtime against zips)
  acgr_loader.CACHE_SCHEMA_VERSION    = 2  (San Pasqual code-suffix keys)
  cgr_loader.CACHE_SCHEMA_VERSION     = 2  (unified normalizer)
  pubschls_loader.CACHE_SCHEMA_VERSION = 5  (combo-EILName name-tiebreaker)

If `tests/unit/test_focus_list.py::test_focus_list_integers_close_to_computed`
fails on step 3, that means the dynamic composite from
`quality.score_school` drifted >5 points from the integer reference
in `src/scoring/schools/focus_list.py`. Refresh procedure:

```bash
# Print the current dynamic composites:
python -c "
from src.scoring.caaspp_loader import load_caaspp
from src.scoring.acgr_loader import load_acgr
from src.scoring.schools.cgr_loader import load_cgr
from src.scoring.schools.quality import score_school
from src.scoring.schools.focus_list import FOCUS_LIST
caaspp, acgr, cgr = load_caaspp(), load_acgr(), load_cgr()
for e in FOCUS_LIST:
    q = score_school(e.school_name, 'high', caaspp=caaspp, acgr=acgr, cgr=cgr)
    print(f'{e.school_name:<50} {q.composite:.1f}' if q.composite else f'{e.school_name:<50} (no data)')
"
```

Edit `src/scoring/schools/focus_list.py` to update each entry's
integer composite to match the printed value (rounded). Then update
the canonical-reference table in
`docs/plans/2026-05-17-school-scoring-complete-sd-coverage.md`
(§Conceptual reference) and the band table in §HS quality landscape
so the plan stays in sync with the data.

---

## Section 5 — Refresh cadence summary

| Data file | Cadence | Trigger | Hard fail-on |
|---|---|---|---|
| CAASPP zip | annual (Oct) | CDE annual research release | n/a — file static |
| ACGR | annual (Jan) | CDE annual release | n/a — file static |
| CGR | annual (Jan) | CDE annual release | n/a — file static |
| pubschls.txt | quarterly | new charter opens / school closes | n/a — file static |
| `top_hs_padmit.json` | annual (Oct) | district choice reports drop | staleness audit >730 days |
| `charter_padmit.json` | annual (Oct) | charter petitions / authorizer reviews | staleness audit >730 days |
| `t2_padmit.json` | annual (Oct) | district choice reports drop | staleness audit >730 days |
| `magnet_padmit.json` | annual (Oct) | district magnet program reports | staleness audit >730 days |
| `school_eligibility.json` | annual | charter petition updates | staleness audit >730 days |
| `audition_base_rates.json` | annual | audition magnet annual reports | staleness audit >730 days (via file-level `_curated_date`, added 2026-05-19) |
| top-HS GeoJSON overlays | per-zone cadence in §J.1 | district boundary publications | staleness >35d for monthly zones |

Single-developer project — automation overhead isn't justified. The
on-demand CLI is the operator's notification mechanism; calendar
reminders or a one-line cron `0 9 1 * *
scripts/check_calibration_staleness.py` are sufficient if you want a
monthly tickler.

---

## Section 6 — Reference

- Plan source: `docs/plans/2026-05-17-school-scoring-complete-sd-coverage.md`
  - §G — staleness behavior matrix (kill-switch + missing-data fallback)
  - §K.1 — calibration staleness module (Φ4.5, shipped)
  - §K.2 — polite-scraper policy (Φ0.5, shipped)
  - §K.4 — annual refresh (this document)
- Code: `src/scoring/schools/calibration_age.py`,
  `scripts/check_calibration_staleness.py`
- Cost: every refresh path is $0 — CDE files free, district reports
  free, OSRM (when Φ7 lands) is local. See plan §"Cost envelope".
