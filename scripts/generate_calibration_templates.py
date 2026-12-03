#!/usr/bin/env python3
"""Emit empty-but-valid calibration-JSON skeletons for Φ4/Φ5/Φ6.

The plan's lottery-layer fidelity depends on three hand-curated JSONs:

    .school_data_cache/top_hs_padmit.json   (J.2 / Φ4 — 22 focus-list HS)
    .school_data_cache/charter_padmit.json  (C.2 / Φ5 — countywide T4 charters)
    .school_data_cache/t2_padmit.json       (C.3 / Φ6 — full T2 in-district set)

Each file is hand-curated from published district + charter reports.
The data-sourcing is manual; this script makes the *structure* concrete
by enumerating every school that needs an entry (sourced from pubschls
+ the canonical focus list) and writing the JSON skeleton with all
fields the staleness audit, access-set enumerator, and J.2 calibration
expect.

The operator opens each emitted JSON, fills in `p_admit`,
`source_published_date`, `source`, and `confidence` from the published
report, and runs `scripts/check_calibration_staleness.py` to confirm
the entries are fresh.

Idempotent: re-running merges new schools into an existing JSON without
clobbering hand-filled p_admit values. Always backs up the prior version
to `<file>.bak.<timestamp>` before write.

Plan reference: §C.2 / §C.3 / §J.2 in
`docs/plans/2026-05-17-school-scoring-complete-sd-coverage.md`.

Usage:
    python scripts/generate_calibration_templates.py
    python scripts/generate_calibration_templates.py --output-dir /tmp/test
    python scripts/generate_calibration_templates.py --target top_hs
    python scripts/generate_calibration_templates.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.scoring.schools.charter_classifier import (
    build_charter_inventory,
)
from src.scoring.schools.focus_list import FOCUS_LIST
from src.scoring.schools.pubschls_loader import is_comprehensive, load_pubschls

logger = logging.getLogger(__name__)

DEFAULT_OUTPUT_DIR = Path(".school_data_cache")
TODAY = time.strftime("%Y-%m-%d")


def _focus_list_for_calibration() -> list[dict]:
    """Derive the script's per-(school, tier) row spec from the canonical FOCUS_LIST.

    The script emits one calibration row per (school, non-T1 tier) pair.
    T1 is filtered out because zoned residents enter at p_admit=1.0 by
    definition — no calibration needed. The canonical FOCUS_LIST stays
    the single source of truth for school names, districts, composites,
    and eligibility/note metadata; this helper just reshapes it into the
    dict format the skeleton-builders consume.

    Tier order is stabilized (T2 < T3 < T4) so emitted JSON is
    diff-stable across runs even though the canonical list stores them
    as a frozenset.
    """
    _TIER_ORDER = {"T2": 0, "T3": 1, "T4": 2}
    out: list[dict] = []
    for s in FOCUS_LIST:
        non_t1 = sorted(
            (t for t in s.tiers if t != "T1"),
            key=lambda t: _TIER_ORDER.get(t, 99),
        )
        entry = {
            "school": s.school_name,
            "district": s.district_name,
            "tiers": non_t1,
            "composite": s.composite,
        }
        if s.eligibility_filter:
            entry["eligibility_filter"] = s.eligibility_filter
        if s.note:
            entry["note"] = s.note
        out.append(entry)
    return out


# Per-(school, tier) row spec derived from src/scoring/schools/focus_list.py.
# Imported by tests; preserved as a module-level name for back-compat.
FOCUS_LIST_HS: list[dict] = _focus_list_for_calibration()


# ---------------------------------------------------------------------------
# Helpers.

def _backup(path: Path) -> None:
    if not path.exists():
        return
    ts = time.strftime("%Y%m%d_%H%M%S")
    backup = path.with_suffix(f"{path.suffix}.bak.{ts}")
    backup.write_text(path.read_text())
    logger.info("backed up %s -> %s", path, backup)


def _write_json(path: Path, data: dict, dry_run: bool) -> None:
    if dry_run:
        logger.info("[dry-run] would write %s (%d entries)", path, len(data.get("by_cds", {}) or data.get("by_school", {})))
        return
    _backup(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    logger.info("wrote %s", path)


def _empty_entry(reason: str = "uncalibrated") -> dict:
    return {
        "p_admit": None,
        "source": "",
        "source_published_date": "",
        "year": None,
        "confidence": "low",
        "note": reason,
    }


def _merge_preserving_filled(existing: dict, fresh: dict, entry_key: str) -> dict:
    """Merge fresh skeleton into existing JSON, preserving filled p_admit.

    For each entry in fresh's `by_*` map:
      - If the same key exists in existing and has a non-None p_admit
        OR a non-empty source field, keep the existing entry intact.
      - Else use the fresh skeleton entry.

    Any keys present in existing but not in fresh are kept (avoid losing
    operator-curated entries to a pubschls re-parse that dropped a row).
    """
    out = dict(existing)  # shallow copy at top level
    out_inner = dict(existing.get(entry_key, {}))
    for k, v in (fresh.get(entry_key) or {}).items():
        if k in out_inner:
            existing_v = out_inner[k]
            if existing_v.get("p_admit") is not None or existing_v.get("source"):
                # operator has filled in; preserve.
                continue
        out_inner[k] = v
    out[entry_key] = out_inner
    return out


def _load_existing_or_empty(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


# ---------------------------------------------------------------------------
# Skeleton builders.

def build_top_hs_padmit_skeleton(pubschls: dict) -> dict:
    """Emit one entry per (focus-list-HS, tier) pair.

    The CDS code is looked up in pubschls by exact school_name match
    (case-insensitive); entries without a CDS hit get an empty `cds`
    field and are keyed by school name only, with a clarifying note.
    """
    by_school: dict[str, dict] = {}

    # Normalize pubschls by lowercased school_name for lookup.
    by_name = {}
    for cds, s in pubschls.items():
        nm = (s.get("school_name") or "").strip().lower()
        if nm and nm not in by_name:
            by_name[nm] = (cds, s)

    for hs in FOCUS_LIST_HS:
        name = hs["school"]
        cds_hit = by_name.get(name.lower())
        for tier in hs["tiers"]:
            key = f"{name} ({tier})"
            entry = _empty_entry(reason=f"focus-list {tier} calibration pending")
            entry["school_name"] = name
            entry["district_name"] = hs["district"]
            entry["tier"] = tier
            entry["composite_at_time_of_curation"] = hs["composite"]
            entry["cds"] = cds_hit[0] if cds_hit else ""
            if "eligibility_filter" in hs:
                entry["eligibility_filter"] = hs["eligibility_filter"]
            if hs.get("note"):
                entry["status_note"] = hs["note"]
            by_school[key] = entry

    return {
        "_schema_version": "1",
        "_workstream": "Φ4 / J.2 — top-HS p_admit calibration",
        "_curated_date": TODAY,
        "_notes": (
            "Skeleton emitted by scripts/generate_calibration_templates.py. "
            "Each entry needs p_admit + source + source_published_date "
            "filled in from the relevant published district or charter "
            "lottery report (CA Ed Code §35160.5 for districts, §47605 "
            "for charters). Confidence stays 'low' until backed by a "
            "source citation."
        ),
        "_calibration_target_set": "v4.1 canonical 22-school focus list (§Conceptual reference)",
        "_keying": "by_school: '{school_name} ({tier})' — composite key isolates per-tier rows",
        "by_school": by_school,
    }


def build_charter_padmit_skeleton(
    pubschls: dict,
    focus_list_names: set[str],
) -> dict:
    """Emit one entry per countywide T4 charter NOT in the focus list.

    Per the plan §C.2, Φ5 covers the non-focus-list charters. Focus-list
    charters (Preuss, HTH NC/HTH/HTH CV, Classical Academy) belong in
    top_hs_padmit.json, not here.
    """
    inv = build_charter_inventory(pubschls)
    by_cds: dict[str, dict] = {}
    for cds, c in inv.items():
        if c["charter_tier"] != "T4":
            continue
        if c["school_name"] in focus_list_names:
            continue  # in focus list, calibrate in top_hs_padmit.json
        if not c.get("level"):
            continue  # non-K12 (preschool / adult)
        entry = _empty_entry(reason="non-focus T4 charter — calibration pending")
        entry["school_name"] = c["school_name"]
        entry["cds"] = cds
        entry["district_name"] = c["district_name"]
        entry["level"] = c["level"]
        by_cds[cds] = entry

    return {
        "_schema_version": "1",
        "_workstream": "Φ5 / C.2 — non-focus T4 charter p_admit calibration",
        "_curated_date": TODAY,
        "_notes": (
            "Skeleton emitted by scripts/generate_calibration_templates.py. "
            "Covers countywide T4 charters NOT in the focus list. Each "
            "entry needs p_admit + source + source_published_date filled "
            "in from the charter's annual lottery report (CA Ed Code "
            "§47605(e)(2)(B)) or the authorizer's per-charter oversight "
            "memo."
        ),
        "by_cds": by_cds,
    }


def build_t2_padmit_skeleton(pubschls: dict) -> dict:
    """Emit one entry per non-charter school in P1/P2/P3 districts.

    Φ6 covers the full T2 in-district inventory across ES + MS + HS for
    every district where T2 fidelity is load-bearing. The skeleton lists
    every comprehensive non-charter school in those districts; the
    operator can drop schools where the district doesn't publish choice
    data.
    """
    p1_p2_p3_districts = {
        "Poway Unified",
        "San Dieguito Union High",
        "San Diego Unified",
        "Coronado Unified",
        "Carlsbad Unified",
        "San Marcos Unified",
        "Vista Unified",
        "Sweetwater Union High",
        "Springfield Union High",
        "Springfield Union",
        "Encinitas Union Elementary",
        "Solana Beach Elementary",
        "Del Mar Union Elementary",
        "Cardiff Elementary",
        "Rancho Santa Fe Elementary",
    }

    by_cds: dict[str, dict] = {}
    for cds, s in pubschls.items():
        if s.get("district_name") not in p1_p2_p3_districts:
            continue
        if s.get("charter"):
            continue  # charters handled in charter_padmit / top_hs_padmit
        if not s.get("level"):
            continue
        # Skip non-comprehensive schools — see `is_comprehensive` in
        # pubschls_loader for the canonical filter set.
        if not is_comprehensive(s):
            continue
        entry = _empty_entry(reason="T2 in-district calibration pending")
        entry["school_name"] = s["school_name"]
        entry["cds"] = cds
        entry["district_name"] = s["district_name"]
        entry["level"] = s["level"]
        by_cds[cds] = entry

    return {
        "_schema_version": "1",
        "_workstream": "Φ6 / C.3 — T2 in-district p_admit calibration",
        "_curated_date": TODAY,
        "_notes": (
            "Skeleton emitted by scripts/generate_calibration_templates.py. "
            "Covers ES + MS + HS in P1/P2/P3 districts. The operator can "
            "drop schools where the district doesn't publish choice data "
            "and rely on the district-default fallback in access_set.py "
            "for those. Source priority: district published school-choice "
            "report (CA Ed Code §35160.5) > board minutes > conservative "
            "default with confidence='low'."
        ),
        "by_cds": by_cds,
    }


# ---------------------------------------------------------------------------
# CLI.

TARGETS = {
    "top_hs": ("top_hs_padmit.json", "build_top_hs_padmit_skeleton"),
    "charter": ("charter_padmit.json", "build_charter_padmit_skeleton"),
    "t2": ("t2_padmit.json", "build_t2_padmit_skeleton"),
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--target",
        choices=list(TARGETS) + ["all"],
        default="all",
        help="Which skeleton to emit (default: all three)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory to write the JSON files to (default: .school_data_cache)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be written, don't touch disk",
    )
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    pubschls = load_pubschls()
    focus_list_names = {hs["school"] for hs in FOCUS_LIST_HS}
    targets = [args.target] if args.target != "all" else list(TARGETS)

    for tgt in targets:
        fname, builder_name = TARGETS[tgt]
        path = args.output_dir / fname
        if builder_name == "build_top_hs_padmit_skeleton":
            fresh = build_top_hs_padmit_skeleton(pubschls)
            entry_key = "by_school"
        elif builder_name == "build_charter_padmit_skeleton":
            fresh = build_charter_padmit_skeleton(pubschls, focus_list_names)
            entry_key = "by_cds"
        elif builder_name == "build_t2_padmit_skeleton":
            fresh = build_t2_padmit_skeleton(pubschls)
            entry_key = "by_cds"
        else:
            continue

        existing = _load_existing_or_empty(path)
        if existing:
            merged = _merge_preserving_filled(existing, fresh, entry_key)
        else:
            merged = fresh
        _write_json(path, merged, args.dry_run)
        n = len(merged.get(entry_key, {}))
        print(f"  {tgt:8s} -> {path} ({n} entries)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
