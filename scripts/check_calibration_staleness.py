#!/usr/bin/env python3
"""On-demand CLI: audit school-scoring calibration JSONs for staleness.

Walks the six calibration JSONs in `DEFAULT_CALIBRATION_FILES` (split
across two audit shapes):

  Per-entry-dated (yields one entry per calibrated row):
    - top_hs_padmit.json     (Φ4 — blocked on data sourcing)
    - charter_padmit.json    (Φ5 — blocked on data sourcing)
    - t2_padmit.json         (Φ6 — blocked on data sourcing)

  File-level-dated via `_curated_date` (yields one __file_level__
  pseudo-entry per file — file-level fallback added 2026-05-19):
    - school_eligibility.json    (Φ8 — shipped)
    - magnet_padmit.json         (Φ16 — shipped)
    - audition_base_rates.json   (Φ8 — shipped)

Writes a summary to `validation/{date}_staleness.json`. Exits non-zero
when ANY entry's `source_published_date` is past `--fail-days`.
(School-priority filtering isn't applied yet — the audit treats all
entries uniformly; per-tier P1-only failure gating is a plan-level
refinement that the Φ4/Φ5/Φ6 data will inform once it's structured.)

Run this before a real search session to confirm the calibration data
underneath the lottery layer is fresh enough to trust. Not auto-
scheduled — single-user project, automation overhead isn't justified.

Today the Φ4/Φ5/Φ6 p_admit JSONs aren't populated (external data
sourcing pending), so the CLI reports `missing_files` warnings for
those three and `n_total=3` for the file-level-audited shipped files.
The audit framework will start firing real warn/fail reports once
the operator fills source_published_date fields per the §K.1 / §J.2
source priorities OR lets the file-level `_curated_date` ages cross
threshold.

Usage:
    python scripts/check_calibration_staleness.py
    python scripts/check_calibration_staleness.py --warn-days 400 --fail-days 730
    python scripts/check_calibration_staleness.py --verbose

Plan reference: docs/plans/2026-05-17-school-scoring-complete-sd-
coverage.md §Workstream K.1.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Allow running from repo root without an editable install.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.scoring.schools.calibration_age import (
    DEFAULT_CALIBRATION_FILES,
    DEFAULT_FAIL_DAYS,
    DEFAULT_WARN_DAYS,
    audit_calibration_files,
    fails_audit,
    write_audit_report,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--warn-days", type=int, default=DEFAULT_WARN_DAYS,
        help=f"age threshold for the warn tier (default {DEFAULT_WARN_DAYS})",
    )
    parser.add_argument(
        "--fail-days", type=int, default=DEFAULT_FAIL_DAYS,
        help=f"age threshold for the fail tier (default {DEFAULT_FAIL_DAYS}); "
             "exceeding this triggers a non-zero exit code",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("validation"),
        help="directory to write the audit report into",
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    log = logging.getLogger("calibration_staleness")

    report = audit_calibration_files(
        DEFAULT_CALIBRATION_FILES,
        warn_days=args.warn_days,
        fail_days=args.fail_days,
    )

    path = write_audit_report(report, log_dir=args.output_dir)
    log.info(
        "Wrote staleness audit to %s (n_total=%d, n_warn=%d, n_fail=%d)",
        path, report.n_total, report.n_warn, report.n_fail,
    )

    # Surface missing calibration files prominently. n_total=0 alone
    # isn't enough — the operator needs to distinguish "skeleton emitted
    # but unfilled" from "skeleton not even emitted yet".
    if report.missing_files:
        log.warning(
            "Calibration files not yet present on disk (%d/%d): %s. "
            "Run `python scripts/generate_calibration_templates.py` "
            "to emit skeletons.",
            len(report.missing_files),
            len(report.file_presence),
            ", ".join(report.missing_files),
        )

    # When all files exist but n_total=0, the operator has skeletons
    # but no calibrated entries — surface that distinct state too.
    if not report.missing_files and report.n_total == 0:
        log.warning(
            "All %d calibration files exist but have 0 entries with "
            "source_published_date populated. Fill in p_admit + source "
            "from published district/charter reports per the Φ4 / "
            "Φ5 / Φ6 workstream specs.",
            len(report.file_presence),
        )

    # Post-template-generator: skeletons are emitted (n_total > 0) but
    # the operator hasn't filled source_published_date on most rows
    # yet — n_unparseable dominates. Surface this distinct from the
    # "fresh-but-aging" state where some entries have real dates.
    if (
        not report.missing_files
        and report.n_total > 0
        and report.n_unparseable >= report.n_total * 0.5
    ):
        pct = 100 * report.n_unparseable // report.n_total
        log.warning(
            "%d/%d entries (%d%%) have no source_published_date — "
            "skeleton rows emitted but operator hasn't filled p_admit + "
            "source from published reports yet. Lottery-layer fidelity "
            "depends on filling these in per §J.2 source priority.",
            report.n_unparseable, report.n_total, pct,
        )

    if fails_audit(report):
        log.error(
            "FAIL: %d calibration entries exceed fail-days=%d. "
            "See %s for details.",
            report.n_fail, args.fail_days, path,
        )
        return 1
    if report.n_warn:
        log.warning(
            "WARN: %d calibration entries past warn-days=%d (no fail yet).",
            report.n_warn, args.warn_days,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
