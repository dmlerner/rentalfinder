#!/usr/bin/env bash
# scripts/refresh_school_data.sh — Φ18 / K.4 annual refresh helper
#
# Automates the CAASPP download (the only CDE file with a stable
# direct-download URL pattern) and prints the curl commands for the
# other three CDE source files (ACGR, CGR, pubschls) so the operator
# can copy-paste them after picking the current-year filename from
# CDE's navigation page.
#
# Why hybrid (auto-CAASPP + manual-rest):
# CDE's ACGR / CGR / pubschls landing pages don't expose a stable
# direct-download URL — the year-specific filename is decided by an
# editorial process and the only authoritative answer is on the
# navigation page. Hard-coding a guessed URL pattern risks downloading
# a 404 page as if it were a data file, which fails silently. The
# runbook (docs/runbooks/school_data_annual_refresh.md §1) documents
# the navigation-page URLs verbatim; this script surfaces them at
# refresh time so the operator doesn't have to context-switch.
#
# Usage:
#   bash scripts/refresh_school_data.sh                 # current year defaults
#   bash scripts/refresh_school_data.sh --year 2025     # bump CAASPP year
#   bash scripts/refresh_school_data.sh --dry-run       # print URLs, no download
#   bash scripts/refresh_school_data.sh --force         # re-download CAASPP even if file exists
#
# Defaults (as of 2026-05): CAASPP=2024, ACGR=24, CGR=23. Bump them as
# CDE publishes each new release.

set -euo pipefail

SCRIPT_DIR="$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
PROJECT_ROOT="$( dirname "$SCRIPT_DIR" )"
CACHE_DIR="$PROJECT_ROOT/.school_data_cache"

CAASPP_YEAR="2024"
ACGR_YEAR="24"
CGR_YEAR="23"
COUNTY="37"
DRY_RUN=0
FORCE=0

while [[ $# -gt 0 ]]; do
    case "$1" in
        --year)        CAASPP_YEAR="$2"; ACGR_YEAR="${2: -2}"; shift 2 ;;
        --caaspp-year) CAASPP_YEAR="$2"; shift 2 ;;
        --acgr-year)   ACGR_YEAR="$2"; shift 2 ;;
        --cgr-year)    CGR_YEAR="$2"; shift 2 ;;
        --dry-run)     DRY_RUN=1; shift ;;
        --force)       FORCE=1; shift ;;
        -h|--help)
            head -n 28 "$0" | tail -n 27
            exit 0
            ;;
        *) echo "unknown arg: $1" >&2; exit 2 ;;
    esac
done

mkdir -p "$CACHE_DIR"

echo "=== School-data refresh ($(date)) ==="
echo "CAASPP_YEAR=$CAASPP_YEAR ACGR_YEAR=$ACGR_YEAR CGR_YEAR=$CGR_YEAR COUNTY=$COUNTY"
echo "Cache dir: $CACHE_DIR"
echo

# ---------------------------------------------------------------------
# 1. CAASPP — automated (stable direct-download URL pattern)
# ---------------------------------------------------------------------
caaspp_url="https://caaspp-elpac.ets.org/caaspp/researchfiles/sb_ca${CAASPP_YEAR}_all_${COUNTY}_csv_v1.zip"
caaspp_dest="$CACHE_DIR/sb_ca${CAASPP_YEAR}_all_${COUNTY}_csv_v1.zip"

echo "[1/4] CAASPP (Smarter Balanced) — auto-download"
echo "  URL:  $caaspp_url"
echo "  Dest: $caaspp_dest"

if [[ -f "$caaspp_dest" && "$FORCE" -eq 0 ]]; then
    size=$(stat -c%s "$caaspp_dest" 2>/dev/null || stat -f%z "$caaspp_dest")
    echo "  SKIP (already exists, size=$size; use --force to re-download)"
elif [[ "$DRY_RUN" -eq 1 ]]; then
    echo "  DRY-RUN (no download)"
else
    tmp="${caaspp_dest}.tmp.$$"
    if curl -fL --retry 3 --retry-delay 2 -o "$tmp" "$caaspp_url"; then
        mv "$tmp" "$caaspp_dest"
        size=$(stat -c%s "$caaspp_dest" 2>/dev/null || stat -f%z "$caaspp_dest")
        echo "  OK (size=$size)"
    else
        rm -f "$tmp"
        echo "  FAILED — investigate URL; runbook §1.1 covers manual download"
        exit 3
    fi
fi
echo

# ---------------------------------------------------------------------
# 2. ACGR / CGR / pubschls — manual download instructions
# ---------------------------------------------------------------------
# These files don't have stable direct-download URLs — CDE publishes
# them via year-specific filenames decided on the navigation page.
# The operator picks the current-year file off the landing page.

cat <<EOF
[2/4] ACGR (HS graduation rates) — MANUAL download
  Landing: https://www.cde.ca.gov/ds/ad/filesacgr.asp
  Download the year-suffixed acgr${ACGR_YEAR}.txt to:
    $CACHE_DIR/acgr${ACGR_YEAR}.txt

[3/4] CGR (college-going rates, 12-month) — MANUAL download
  Landing: https://www.cde.ca.gov/ds/ad/filescgr12.asp
  Download the year-suffixed cgr12mo${CGR_YEAR}.txt to:
    $CACHE_DIR/cgr12mo${CGR_YEAR}.txt

[4/4] pubschls (CDE Public Schools Directory) — MANUAL download
  Landing: https://www.cde.ca.gov/ds/sd/sd/filespubschls.asp
  Download pubschls.txt (tab-delimited) to:
    $CACHE_DIR/pubschls.txt

EOF

# ---------------------------------------------------------------------
# 3. Bookkeeping — invalidate parsed-JSON caches so loaders re-parse
# ---------------------------------------------------------------------
# Loaders auto-rebuild on schema-version bumps, but explicit deletion
# is the deterministic path on raw-source refresh (the source files
# changed but the loader's CACHE_SCHEMA_VERSION sentinel didn't).

if [[ "$DRY_RUN" -eq 0 ]]; then
    echo "=== Invalidating parsed-JSON caches ==="
    for cache_json in \
        "$CACHE_DIR/caaspp_parsed.json" \
        "$CACHE_DIR/caaspp_multi_year.json" \
        "$CACHE_DIR/acgr_parsed.json" \
        "$CACHE_DIR/cgr12mo${CGR_YEAR}_parsed.json" \
        "$CACHE_DIR/pubschls_parsed.json"
    do
        if [[ -f "$cache_json" ]]; then
            rm -f "$cache_json"
            echo "  removed $cache_json"
        fi
    done
    echo
fi

echo "=== Refresh complete ==="
echo "Next steps (per docs/runbooks/school_data_annual_refresh.md):"
echo "  1. Complete the manual downloads above (ACGR/CGR/pubschls)."
echo "  2. Update loader default-path constants if year suffixes"
echo "     changed (grep for sb_ca${CAASPP_YEAR}_all_${COUNTY},"
echo "     acgr${ACGR_YEAR}.txt, cgr12mo${CGR_YEAR}.txt in src/scoring/)."
echo "  3. Refresh per-tier calibration JSONs (runbook §2)."
echo "  4. Validation pass:"
echo "       python scripts/check_calibration_staleness.py --verbose"
echo "       python -m pytest tests/integration/test_top_hs_fidelity.py -q"
echo "       python -m pytest tests/unit/ -q"
