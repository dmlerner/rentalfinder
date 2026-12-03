#!/usr/bin/env python3
"""On-demand CLI: inspect the school-scoring breakdown for one address.

Given a lat/lon, prints the assigned T1 schools at every level, the
per-level quality components, the access-set envelope, the top-HS
reachability summary, the eligibility filter status, and the K.1
calibration freshness audit (global max age across the calibration
JSONs on disk). Useful for comparing two addresses side-by-side
without re-running the full pipeline + writing to a sheet.

Usage:
    python scripts/inspect_school_score.py 39.296 -105.176
    python scripts/inspect_school_score.py 39.296 -105.176 --user alex
    python scripts/inspect_school_score.py 32.928 -117.198 --no-lottery
    python scripts/inspect_school_score.py 32.928 -117.198 --json

The --user flag pulls eligibility + kill-switch flags from the
user's config so the breakdown matches what would appear in their
sheet. Without --user, defaults apply (eligibility off, lottery on).

Companion CLI: scripts/check_calibration_staleness.py for the global
calibration freshness audit.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

logger = logging.getLogger(__name__)


def _format_value(v, fmt: str = "{:.2f}") -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)):
        try:
            return fmt.format(v)
        except (ValueError, TypeError):
            return str(v)
    return str(v)


def _print_section(title: str, rows: list[tuple[str, object]]) -> None:
    print(f"\n{title}")
    print("-" * len(title))
    for label, value in rows:
        print(f"  {label:<32s} {value}")


def inspect_score(
    lat: float,
    lon: float,
    user_id: str | None = None,
    lottery_layer_enabled: bool | None = None,
) -> dict:
    """Compute the full school-scoring breakdown for one (lat, lon)."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.schools.caaspp_trend import load_caaspp_multi_year
    from src.scoring.schools.house import score_house

    user_eligibility = None
    config_lottery_enabled = True
    if user_id:
        from src.user_config import load_user_config, user_school_eligibility
        try:
            cfg = load_user_config(user_id)
            user_eligibility = user_school_eligibility(cfg)
            scoring_cfg = getattr(cfg, "school_scoring", None) or {}
            config_lottery_enabled = bool(scoring_cfg.get("lottery_layer_enabled", True))
        except Exception as e:
            logger.warning("Could not load user config for %s: %s", user_id, e)

    effective_lottery = (
        lottery_layer_enabled
        if lottery_layer_enabled is not None
        else config_lottery_enabled
    )

    caaspp = load_caaspp()
    acgr = load_acgr()
    cgr = load_cgr()
    trend = load_caaspp_multi_year()

    h = score_house(
        lat, lon,
        caaspp=caaspp, acgr=acgr, cgr=cgr, caaspp_trend=trend,
        user_eligibility=user_eligibility,
        lottery_layer_enabled=effective_lottery,
    )

    return {
        "house": h,
        "user_id": user_id,
        "user_eligibility": user_eligibility,
        "lottery_layer_enabled": effective_lottery,
    }


def render_human(result: dict, lat: float, lon: float) -> None:
    """Pretty-print the breakdown to stdout."""
    h = result["house"]
    print(f"\n========= School-score breakdown for ({lat:.5f}, {lon:.5f}) =========")
    print(f"User profile : {result['user_id'] or '(none — defaults)'}")
    print(f"Lottery layer: {'enabled' if result['lottery_layer_enabled'] else 'DISABLED (kill switch)'}")
    if result["user_eligibility"]:
        e = result["user_eligibility"]
        print(f"Eligibility  : income_restricted={e.income_restricted_eligible}, "
              f"first_gen={e.first_gen_college_eligible}, "
              f"language={e.language_immersion_eligible}, "
              f"audition_discount={e.audition_skill_discount:.2f}")

    _print_section("Assigned schools (T1)", [
        (f"ES  ({h.assigned_E.confidence})", h.assigned_E.school_name or "—"),
        (f"MS  ({h.assigned_M.confidence})", h.assigned_M.school_name or "—"),
        (f"HS  ({h.assigned_H.confidence})", h.assigned_H.school_name or "—"),
        ("District (HS)", h.assigned_H.district_name or "—"),
    ])

    _print_section("Quality components (HS)", [
        ("CAASPP ELA %",        _format_value(h.quality_H.caaspp_ela_pct) if h.quality_H else "—"),
        ("CAASPP Math %",       _format_value(h.quality_H.caaspp_math_pct) if h.quality_H else "—"),
        ("Top-quartile %",      _format_value(h.quality_H.caaspp_top_quartile_pct) if h.quality_H else "—"),
        ("Graduation rate",     _format_value(h.quality_H.grad_rate) if h.quality_H else "—"),
        ("A-G rate",            _format_value(h.quality_H.ag_rate) if h.quality_H else "—"),
        ("CGR total %",         _format_value(h.quality_H.college_going_rate) if h.quality_H else "—"),
        ("CGR 4-year %",        _format_value(h.quality_H.four_year_college_rate) if h.quality_H else "—"),
        ("UC/CSU %",            _format_value(h.quality_H.uc_csu_rate) if h.quality_H else "—"),
    ])

    _print_section("Per-level composite (0-100)", [
        ("ES",                  _format_value(h.quality_E.composite) if h.quality_E else "—"),
        ("MS",                  _format_value(h.quality_M.composite) if h.quality_M else "—"),
        ("HS",                  _format_value(h.quality_H.composite) if h.quality_H else "—"),
    ])

    # Four signals, each measuring a different thing:
    #   Floor   = years_weighted(q.floor) — the broad-attainment floor
    #             (CAASPP + grad_rate + ag_rate). Honored as the lower
    #             bound on envelope_composite per the score_house
    #             docstring contract.
    #   T1 comp = years_weighted(q.composite) — the trend-blended
    #             composite (floor*0.55 + ceiling*0.35 + trend*0.10
    #             on HS/ES; floor-only on MS). Can be lower than Floor
    #             when ceiling+trend pull the blend down.
    #   T1 honored = years_weighted(max(q.floor, q.composite)) —
    #             the per-level baseline that score_house feeds into
    #             envelope_score after the contract clamp.
    #   Envelope = T1 honored + access lift from T2/T3/T4 (the
    #             p_admit-weighted excess over T1-honored across
    #             enumerated options).
    #
    # Showing all four lets the reader see (a) whether trend/ceiling
    # is dragging the headline below the floor (Floor > T1 comp), and
    # (b) how much of the envelope - T1-honored gap comes purely from
    # lottery access vs. from the floor-honor clamp.
    from src.scoring.schools.house import _years_weighted

    per_level_composite = {
        "elementary": h.quality_E.composite if h.quality_E else None,
        "middle":     h.quality_M.composite if h.quality_M else None,
        "high":       h.quality_H.composite if h.quality_H else None,
    }
    per_level_t1_honored = {}
    for lvl, q in (("elementary", h.quality_E), ("middle", h.quality_M), ("high", h.quality_H)):
        if q is None or q.composite is None:
            per_level_t1_honored[lvl] = None
        elif q.floor is not None:
            per_level_t1_honored[lvl] = max(q.composite, q.floor)
        else:
            per_level_t1_honored[lvl] = q.composite

    t1_c = _years_weighted(per_level_composite)
    t1_honored_c = _years_weighted(per_level_t1_honored)
    access_lift = (
        h.envelope_composite - t1_honored_c
        if (h.envelope_composite is not None and t1_honored_c is not None)
        else None
    )
    _print_section("Aggregate scores", [
        ("Floor (years-weighted q.floor)",     _format_value(h.floor_composite)),
        ("T1 composite (q.composite)",         _format_value(t1_c)),
        ("T1 honored (max floor, comp)",       _format_value(t1_honored_c)),
        ("Envelope (T1 honored + access)",     _format_value(h.envelope_composite)),
        ("Access lift (T2/T3/T4 only)",        _format_value(access_lift)),
        ("House confidence",                   h.confidence),
    ])

    if h.top_hs_access is not None:
        t = h.top_hs_access
        _print_section("Top-HS reachability (J.4)", [
            ("T1 — zoned",          _format_value(t.top_hs_reachable_T1)),
            ("T2 — in-district",    _format_value(t.top_hs_reachable_T2)),
            ("T3 — IDT",            _format_value(t.top_hs_reachable_T3)),
            ("T4 — countywide",     _format_value(t.top_hs_reachable_T4)),
            ("Best p_admit (any)",  _format_value(t.top_hs_best_padmit)),
            ("Best p_admit (non-T4)",_format_value(t.top_hs_best_padmit_non_t4)),
        ])
        if t.top_hs_access_summary:
            print("\n  Top-HS access summary:")
            for entry in t.top_hs_access_summary.split("; "):
                print(f"    - {entry}")
        else:
            print("\n  (no top-HS reachable at this address)")

    # K.1 staleness — surface the global max calibration age. Sources
    # the age directly from `_calibration_max_age()` (not from
    # `h.to_flat_dict()`, which intentionally doesn't carry it — that
    # field is populated by `UserScorer._schools_to_details` for the
    # per-listing sheet path, not by the per-address scoring path).
    # Pre-2026-05-19 this CLI sourced from h.to_flat_dict() and so
    # always rendered "no calibration entries" even after file-level
    # entries (magnet_padmit / audition_base_rates) shipped.
    from src.scoring.user_scorer import _calibration_max_age
    age = _calibration_max_age()
    _print_section("Calibration freshness (K.1)", [
        ("Max age (days)",      _format_value(age, "{:.0f}") if age is not None else "—"),
        ("Status",              _calibration_status(age)),
    ])

    print()


def _calibration_status(age: int | None) -> str:
    """Render the K.1 §G traffic-light status for the calibration age.

    Imports the threshold defaults from `calibration_age` so the CLI
    labels stay in sync if the module-level defaults change. (If a
    future operator overrides warn/fail via flags, those overrides
    don't flow through here — but the K.1 CLI is the source of truth
    for thresholded auditing; this inspect CLI just shows freshness.)
    """
    from src.scoring.schools.calibration_age import (
        DEFAULT_FAIL_DAYS,
        DEFAULT_WARN_DAYS,
    )
    if age is None:
        return "no calibration entries on disk yet"
    if age >= DEFAULT_FAIL_DAYS:
        return f"FAIL — stale beyond fail_days ({DEFAULT_FAIL_DAYS}d default)"
    if age >= DEFAULT_WARN_DAYS:
        return f"WARN — past warn_days ({DEFAULT_WARN_DAYS}d default)"
    return "fresh"


def render_json(result: dict, lat: float, lon: float) -> None:
    """Emit the breakdown as a JSON object (pipe-friendly)."""
    from src.scoring.user_scorer import _calibration_max_age
    h = result["house"]
    out = {
        "lat": lat,
        "lon": lon,
        "user_id": result["user_id"],
        "lottery_layer_enabled": result["lottery_layer_enabled"],
        "assigned": {
            "elementary": h.assigned_E.to_dict(),
            "middle": h.assigned_M.to_dict(),
            "high": h.assigned_H.to_dict(),
        },
        "scores": h.to_flat_dict(),
        # K.1 calibration freshness — sourced from the audit helper
        # for the same reason as the human renderer (988d52c4):
        # h.to_flat_dict() doesn't carry it. JSON consumers that
        # pipe inspect_school_score into a tooling layer can now
        # surface freshness alongside scores.
        "calibration": {
            "max_age_days": _calibration_max_age(),
            "status": _calibration_status(_calibration_max_age()),
        },
    }
    print(json.dumps(out, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("lat", type=float, help="WGS84 latitude")
    parser.add_argument("lon", type=float, help="WGS84 longitude")
    parser.add_argument("--user", help="User ID — pulls eligibility + kill-switch from their config")
    parser.add_argument(
        "--no-lottery",
        action="store_true",
        help="Force lottery_layer_enabled=False (overrides user config)",
    )
    parser.add_argument(
        "--with-lottery",
        action="store_true",
        help="Force lottery_layer_enabled=True (overrides user config)",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of human-readable text")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(message)s",
    )

    lottery_override: bool | None = None
    if args.no_lottery and args.with_lottery:
        parser.error("--no-lottery and --with-lottery are mutually exclusive")
    if args.no_lottery:
        lottery_override = False
    elif args.with_lottery:
        lottery_override = True

    result = inspect_score(
        args.lat, args.lon,
        user_id=args.user,
        lottery_layer_enabled=lottery_override,
    )
    if args.json:
        render_json(result, args.lat, args.lon)
    else:
        render_human(result, args.lat, args.lon)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
