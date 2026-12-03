"""Per-house school score: boundary-assigned schools → composite.

The headline computation:

    house.assigned_E  = SABS lookup at (lat, lon), level=elementary
    house.assigned_M  = SABS lookup at (lat, lon), level=middle
    house.assigned_H  = SABS lookup at (lat, lon), level=high

    house.score_E     = quality.score_school(assigned_E)
    house.score_M     = quality.score_school(assigned_M)
    house.score_H     = quality.score_school(assigned_H)

    house.floor       = years-weighted sum of (per-level floor scores)
    house.composite   = years-weighted sum of (per-level composite scores)

Years-at-level weighting (TK + K–6 = 7 elem, 7–8 = 2 mid, 9–12 = 4 hi),
but with the user's preference to weight HS more heavily since it is
most directly tied to college outcomes and is the most-committed
decade of family life:

    elementary: 0.30
    middle:     0.20
    high:       0.50

These can be tuned per user later. Today they reflect the existing
school_scorer.py weights (HS=0.50, MS=0.25, ES=0.15 + charter 0.10),
re-normalized to sum to 1 and slightly rebalanced toward elementary
since the user has several years of elementary ahead and elementary is the longest
stretch.

The envelope (T2–T4 access tiers) is wired via `enumerate_access_set`
(called per-level inside `score_house`), and ceiling signals are
computed by `quality.py` (HS: 4-year college rate + UC/CSU rate; ES:
top-quartile CAASPP per Φ17). The output shape on `HouseSchoolScore`
is the contract the Φ1 / I.4 sheet column wiring depends on.

Φ8 eligibility filtering, §G `lottery_layer_enabled` kill switch, and
J.4 top-HS reachability flags are also threaded through here — see
the function signature kwargs.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, asdict
from typing import Literal

from src.scoring.schools.access_set import (
    AccessOption,
    enumerate_access_set,
    envelope_score,
)
from src.scoring.schools.boundary import AssignedSchool, assign_schools
from src.scoring.schools.district_inference import (
    infer_assigned_school,
    infer_district,
)
from src.scoring.schools.eligibility import (
    EligibilityDB,
    UserSchoolEligibility,
    load_eligibility_db,
)
from src.scoring.schools.pubschls_loader import load_pubschls
from src.scoring.schools.quality import SchoolQuality, score_school
from src.scoring.schools.top_hs_access import (
    TopHSAccessSummary,
    compute_top_hs_access,
)

logger = logging.getLogger(__name__)

Level = Literal["elementary", "middle", "high"]

# Years-at-level weights. Adjust per user later.
LEVEL_WEIGHTS: dict[Level, float] = {
    "elementary": 0.30,
    "middle": 0.20,
    "high": 0.50,
}


@dataclass(frozen=True)
class HouseSchoolScore:
    """Per-house school score, exposing components so the sheet can audit.

    `floor_composite` is the score the household is *guaranteed* via
    boundary assignment. `envelope_composite` will be ≥ floor once the
    access_set module lands and credits choice/charter access. Today
    they are equal.
    """

    # Assigned schools (T1 floor)
    assigned_E: AssignedSchool | None
    assigned_M: AssignedSchool | None
    assigned_H: AssignedSchool | None

    # Per-level quality of assigned schools
    quality_E: SchoolQuality | None
    quality_M: SchoolQuality | None
    quality_H: SchoolQuality | None

    # Aggregate scores (0-100), years-weighted
    floor_composite: float | None
    envelope_composite: float | None      # == floor_composite until access_set lands
    ceiling_composite: float | None       # None until ceiling loaders land
    trend_composite: float | None         # None until trend loader lands

    # Confidence (lowest of the three per-level confidences;
    # "uncovered" if any level is uncovered)
    confidence: str

    # J.4 — top-HS reachability summary for the HS level. None when
    # SABS is unavailable (pubschls not loaded → no access-set
    # enumeration). Populated by score_house().
    top_hs_access: TopHSAccessSummary | None = None

    def to_dict(self) -> dict:
        out = {}
        for k, v in asdict(self).items():
            out[k] = v
        return out

    def to_flat_dict(self) -> dict:
        """Flatten for sheet-column output. Keys map 1:1 to sheet columns.

        Intentionally does NOT include the K.1 calibration-staleness
        fields (`school_calibration_max_age_days`, `school_horizon_caveat`).
        Those are pipeline-global signals computed once per-pipeline-run
        from the calibration JSONs on disk, not per-house from
        `HouseSchoolScore` state. They're populated by
        `UserScorer._schools_to_details` for the per-listing sheet path
        (where the global staleness signal IS appropriate alongside
        scores) and by `scripts/inspect_school_score.py` for the
        operator CLI path. Per-address consumers (sentinel tests, drift
        audits) that only need scoring state get a leaner result without
        a stale-calibration-age field bleeding into their assertions.

        See commits 988d52c4a42c (inspect CLI sourcing fix) and
        eeb6aca8537a (JSON renderer fix) for the bug class this guard
        prevents — when the calibration field WAS thought to be
        populated here, both inspect renderers silently emitted
        "no calibration entries on disk yet" forever.
        """
        def _nm(s: AssignedSchool | None) -> str | None:
            return s.school_name if s is not None else None

        def _conf(s: AssignedSchool | None) -> str | None:
            return s.confidence if s is not None else None

        def _floor(q: SchoolQuality | None) -> float | None:
            return q.floor if q is not None else None

        def _composite(q: SchoolQuality | None) -> float | None:
            return q.composite if q is not None else None

        # Years-weighted T1-honored baseline = max(floor, composite)
        # per level. After 9d36b27 (envelope >= floor clamp), the per-
        # level envelope starts from max(floor, composite); using a
        # raw-composite baseline for the lift would conflate the
        # floor-clamp bump with the actual T2/T3/T4 contribution. The
        # honored baseline isolates the pure access-lift component so
        # the sheet's school_access_lift column accurately reflects
        # how much the lottery layer contributes beyond what the
        # household is already guaranteed.
        def _t1_honored(q):
            if q is None or q.composite is None:
                return None
            if q.floor is None:
                return q.composite
            return max(q.composite, q.floor)
        t1_honored = _years_weighted({
            "elementary": _t1_honored(self.quality_E),
            "middle":     _t1_honored(self.quality_M),
            "high":       _t1_honored(self.quality_H),
        })
        lift = None
        if t1_honored is not None and self.envelope_composite is not None:
            lift = self.envelope_composite - t1_honored

        out = {
            "school_assigned_E": _nm(self.assigned_E),
            "school_assigned_M": _nm(self.assigned_M),
            "school_assigned_H": _nm(self.assigned_H),
            "school_assigned_E_conf": _conf(self.assigned_E),
            "school_assigned_M_conf": _conf(self.assigned_M),
            "school_assigned_H_conf": _conf(self.assigned_H),
            "school_score_E": _composite(self.quality_E),
            "school_score_M": _composite(self.quality_M),
            "school_score_H": _composite(self.quality_H),
            "school_floor": self.floor_composite,
            "school_envelope": self.envelope_composite,
            "school_access_lift": lift,
            "school_confidence": self.confidence,
        }
        # J.4 — top-HS reachability flags (when computed). Surfaced into
        # the flat dict so the Φ1 sheet column wiring renders them in
        # custom_scores.TopHSAccessT1 / T2 / T3 / T4 / TopHSBestPAdmit /
        # TopHSConfList without further plumbing.
        if self.top_hs_access is not None:
            out.update(self.top_hs_access.to_custom_scores())
        return out


def _years_weighted(per_level: dict[Level, float | None]) -> float | None:
    """Weighted blend across levels using LEVEL_WEIGHTS; missing levels redistribute."""
    total_w = 0.0
    weighted = 0.0
    for level, w in LEVEL_WEIGHTS.items():
        v = per_level.get(level)
        if v is None:
            continue
        weighted += w * v
        total_w += w
    if total_w <= 0:
        return None
    return weighted / total_w


def resolve_assigned_cds(
    assigned: AssignedSchool,
    pubschls: dict | None,
) -> str | None:
    """Resolve an AssignedSchool's full 14-char pubschls CDS.

    Bridges between the two ncessch formats the pipeline carries:
      - SABS path: AssignedSchool.ncessch is the 12-digit
        `leaid (7) + school_id (5)` form (e.g. '061288001451') and
        `leaid` is the separate 7-digit district NCES ID. Pubschls
        stores `district_code` (7) and `ncessch` (5) separately; we
        match SABS's leaid against pubschls.district_code AND SABS's
        ncessch[7:] against pubschls.ncessch.
      - Φ14 inference path: AssignedSchool.ncessch is the 5-digit
        pubschls-form `school_id`; `leaid` is None. We trust the
        ncessch-only match because the inference source IS pubschls
        (audit confirmed 0 ncessch collisions across SD-county
        districts in current pubschls).

    Returns the full 14-char CDS string when found, None otherwise.
    Returns None when:
      - pubschls is unavailable (deployment without pubschls.txt)
      - AssignedSchool has no ncessch (uncovered + inference failed)
      - No pubschls record matches (rare; would indicate
        SABS-vs-pubschls roster drift)

    Consumers:
      - access_set CDS-based dedup (catches renamed schools like
        SABS 'Serra High' / pubschls 'Canyon Hills High')
      - score_school CAASPP code threading (caaspp_code = cds[-7:],
        disambiguates the 21 SD-county same-name multi-district
        cases — four Central Elementarys, Johnson/Jefferson/Magnolia
        pairs, etc.)
    """
    if pubschls is None or not assigned.ncessch:
        return None
    leaid_target = (assigned.leaid or "").lstrip("0") or "0"
    if len(assigned.ncessch) == 12:
        # SABS shape: split into leaid (7) + ncessch (5).
        short_ncessch = (assigned.ncessch[7:].lstrip("0")) or "0"
    else:
        # Φ14 shape: ncessch is already the 5-digit school_id.
        short_ncessch = (assigned.ncessch.lstrip("0")) or "0"

    for cds, rec in pubschls.items():
        rec_ncessch = (rec.get("ncessch") or "").lstrip("0") or "0"
        if rec_ncessch != short_ncessch:
            continue
        # SABS path: leaid is set → must also match district_code.
        # Φ14 path: leaid is None → trust the ncessch-only match.
        if assigned.leaid:
            rec_dcode = (rec.get("district_code") or "").lstrip("0") or "0"
            if rec_dcode != leaid_target:
                continue
        return cds
    return None


def rollup_confidence(per_level_confs: tuple[str, ...] | list[str]) -> str:
    """Roll up per-level AssignedSchool.confidence values into the house score.

    Priority (highest-attention first):
        "ambiguous" — §J.1 overlay-conflict result; manual triage
        "low"       — Φ14 inferred-school path, or "uncovered" no-signal
        "high"      — every level resolved cleanly from SABS / overlay

    `ambiguous` beats `low` because the user has an actionable follow-up
    (triage the overlay conflict) that the `low` case doesn't.
    `uncovered` flows to house-level `low` — a level we couldn't even
    infer should drag the listing's confidence down.

    Exposed as a module-level function so tests can exercise it directly
    rather than re-implementing the priority order inline.
    """
    if "ambiguous" in per_level_confs:
        return "ambiguous"
    if "uncovered" in per_level_confs or "low" in per_level_confs:
        return "low"
    return "high"


def score_house(
    lat: float,
    lon: float,
    *,
    caaspp: dict | None,
    acgr: dict | None,
    cgr: dict | None = None,
    caaspp_trend: dict | None = None,
    user_eligibility: UserSchoolEligibility | None = None,
    eligibility_db: EligibilityDB | None = None,
    lottery_layer_enabled: bool = True,
) -> HouseSchoolScore:
    """Score a house at (lat, lon) for school quality.

    Args:
        lat, lon: WGS84 coordinates of the house.
        caaspp: parsed CAASPP dict from caaspp_loader.load_caaspp().
        acgr: parsed ACGR dict from acgr_loader.load_acgr().
        cgr: parsed CGR dict from cgr_loader.load_cgr() (HS ceiling).
        caaspp_trend: multi-year CAASPP from caaspp_trend.load_caaspp_multi_year().
        user_eligibility: optional per-user eligibility profile. Threaded
            into the access-set enumerator so that structural filters
            (income / first-gen / language) drop ineligible schools and
            audition-required schools get their p_admit multiplied by
            `audition_skill_discount`. When None, no eligibility logic
            runs (legacy behavior).
        eligibility_db: optional pre-loaded EligibilityDB. When
            `user_eligibility` is supplied without `eligibility_db`, the
            DB is lazy-loaded from the default cache path and reused
            across all three levels in this call.
        lottery_layer_enabled: §G kill switch. When False, T2/T3/T4
            access-set enumeration is skipped entirely and the envelope
            equals the floor for every listing. Use this to diagnose a
            suspected lottery-layer bug without affecting the floor
            signal. Default True (normal operation).

    Returns:
        HouseSchoolScore with per-level + composite scores and assigned
        school names.
    """
    assigned = assign_schools(lat, lon)
    aE, aM, aH = assigned["elementary"], assigned["middle"], assigned["high"]

    # Φ14 / B.3+B.4 — for SABS-uncovered levels, fill in the floor
    # signal by inferring the nearest comprehensive non-charter school
    # at level. Marked confidence="low". This achieves the Φ14 promise
    # of 100% coverage for SD county.
    pubschls_for_inference: dict | None = None
    try:
        pubschls_for_inference = load_pubschls()
    except FileNotFoundError:
        pubschls_for_inference = None

    def _demote_if_stale(a: AssignedSchool) -> AssignedSchool:
        """Demote a SABS-high assignment to uncovered when the school
        is missing from current pubschls (stale-roster case).

        SABS is frozen at the 2015-16 roster; CDE pubschls is current.
        15 SD-county SABS-zoned schools have since closed / been
        renamed without preserving their NCES ID (Beaumont Elementary
        in Vista USD, E.G. Garrison in Oceanside USD, San Diego
        International Studies in SDUSD, etc.). For addresses zoned
        to one of these defunct schools, the SABS-high assignment
        carries a stale name with no current quality data — the user
        sees a nonexistent school in their audit output. Demoting to
        uncovered triggers Φ14 nearest-school inference to fill in
        a real current-roster school at low confidence.

        Preserves district_name so the access_set still enumerates
        in-district T2 options (the address is still geographically
        in the district even if its specific SABS school no longer
        exists).
        """
        if a.confidence != "high" or not a.ncessch:
            return a
        if pubschls_for_inference is None:
            return a
        if resolve_assigned_cds(a, pubschls_for_inference) is not None:
            return a
        return AssignedSchool(
            level=a.level,
            school_name=None,
            ncessch=None,
            leaid=None,
            district_name=a.district_name,
            confidence="uncovered",
        )

    def _maybe_infer(a: AssignedSchool, level: Level) -> AssignedSchool:
        if a.confidence != "uncovered":
            return a
        if pubschls_for_inference is None:
            return a
        s = infer_assigned_school(lat, lon, level, pubschls_for_inference)
        if s is None:
            return a
        return AssignedSchool(
            level=level,
            school_name=s.get("school_name"),
            ncessch=s.get("ncessch") or None,
            leaid=None,
            district_name=s.get("district_name") or None,
            confidence="low",
        )

    # Demote stale SABS assignments first, then Φ14-infer for any
    # level left uncovered (whether from SABS no-hit, "Unassigned"
    # polygon, or stale-roster demotion).
    aE = _maybe_infer(_demote_if_stale(aE), "elementary")
    aM = _maybe_infer(_demote_if_stale(aM), "middle")
    aH = _maybe_infer(_demote_if_stale(aH), "high")

    # Resolve each assignment's full pubschls CDS so:
    #  - access_set's CDS-based dedup catches renamed schools (SABS
    #    "Serra High" -> pubschls "Canyon Hills High"); and
    #  - score_school's CAASPP code threading disambiguates same-name
    #    multi-district schools (four "Central Elementary"s, the
    #    Johnson/Jefferson/Magnolia/Montgomery pairs, etc.). Code is
    #    cds[-7:].
    cds_E = resolve_assigned_cds(aE, pubschls_for_inference)
    cds_M = resolve_assigned_cds(aM, pubschls_for_inference)
    cds_H = resolve_assigned_cds(aH, pubschls_for_inference)
    code_E = cds_E[-7:] if cds_E else None
    code_M = cds_M[-7:] if cds_M else None
    code_H = cds_H[-7:] if cds_H else None

    qE = qM = qH = None
    if aE.school_name:
        qE = score_school(aE.school_name, "elementary",
                          caaspp=caaspp, acgr=acgr, cgr=cgr, caaspp_trend=caaspp_trend,
                          school_code=code_E)
    if aM.school_name:
        qM = score_school(aM.school_name, "middle",
                          caaspp=caaspp, acgr=acgr, cgr=cgr, caaspp_trend=caaspp_trend,
                          school_code=code_M)
    if aH.school_name:
        qH = score_school(aH.school_name, "high",
                          caaspp=caaspp, acgr=acgr, cgr=cgr, caaspp_trend=caaspp_trend,
                          school_code=code_H)

    per_level_floor = {
        "elementary": qE.floor if qE else None,
        "middle":     qM.floor if qM else None,
        "high":       qH.floor if qH else None,
    }
    # Per-level envelope: T1 composite + T2/T4 weighted excess.
    # Starts at the T1 composite, then enumerate_access_set surfaces
    # in-district choice and charter options; envelope_score adds
    # p_admit * (option_quality - floor) for options above the floor.
    # Reuses `pubschls_for_inference` so we don't reload the same file.
    pubschls = pubschls_for_inference

    # Per-level composite default = quality.composite (floor + ceiling +
    # trend blend). When the §G kill switch is engaged, fall back to
    # per-level floor only so the years-weighted envelope equals the
    # years-weighted floor exactly — matching the §G acceptance criterion
    # 'envelope == floor for every listing'.
    if lottery_layer_enabled:
        per_level_composite: dict[Level, float | None] = {
            "elementary": qE.composite if qE else None,
            "middle":     qM.composite if qM else None,
            "high":       qH.composite if qH else None,
        }
    else:
        per_level_composite = {
            "elementary": qE.floor if qE else None,
            "middle":     qM.floor if qM else None,
            "high":       qH.floor if qH else None,
        }

    # Φ8 — load eligibility DB once and reuse across the three level
    # enumerations. Skipping the load entirely when no user_eligibility
    # is supplied keeps the legacy path zero-cost.
    elig_db_local: EligibilityDB | None = None
    if user_eligibility is not None:
        elig_db_local = eligibility_db if eligibility_db is not None else load_eligibility_db()

    # J.4 — capture the HS-level access options across the per-level
    # loop so we can compute top-HS reachability after the loop ends.
    hs_options_captured: list[AccessOption] = []

    # §G kill switch — when lottery_layer_enabled is False, skip the
    # entire access-set enumeration loop. Per-level composite stays
    # equal to the floor (T1) score; envelope == floor for every
    # listing. Verified by test_school_scoring_killswitch.py.
    if pubschls is not None and lottery_layer_enabled:
        for level, q, a, t1_cds in (
            ("elementary", qE, aE, cds_E),
            ("middle",     qM, aM, cds_M),
            ("high",       qH, aH, cds_H),
        ):
            # T1-fallback district inference: when SABS leaves this level
            # uncovered, infer the district from nearest pubschls school
            # at level so T2 enumeration isn't silently dropped. T4 is
            # address-independent and runs regardless.
            district = a.district_name
            if district is None and a.confidence == "uncovered":
                district = infer_district(lat, lon, level, pubschls)

            opts = enumerate_access_set(
                lat, lon,
                assigned_district=district,
                level=level,
                pubschls=pubschls,
                user_eligibility=user_eligibility,
                eligibility_db=elig_db_local,
                # Skip the T1 school from T2/T4 enumeration. CDS is the
                # robust primary key — covers the 20 SD-county schools
                # whose SABS schnam differs from current pubschls name
                # (SABS is frozen at 2015-16; a school renamed since
                # would otherwise re-appear in T2 under its new name
                # as if it were a different school). assigned_school_name
                # is the legacy fallback for paths where CDS resolution
                # failed (rare — pubschls was missing or no ncessch).
                assigned_school_name=a.school_name,
                assigned_cds=t1_cds,
            )
            if level == "high":
                hs_options_captured = list(opts)

            # "No T1, no T4" semantics: if there's no floor signal AND
            # no reachable options, leave the per-level composite as
            # None rather than calling envelope_score(0, [], {}) = 0.
            # Forcing 0 here would falsely penalize the years-weighted
            # average for rural addresses (Mountain Empire, Borrego)
            # that have neither a T1 zone nor a T4 charter in range —
            # None correctly says "no signal at this level".
            if (q is None or q.composite is None) and not opts:
                per_level_composite[level] = None
                continue

            option_qualities: dict[str, float] = {}
            for opt in opts:
                # Thread CDS-suffix (last 7 chars) to score_school so
                # the per-option lookup disambiguates same-name multi-
                # district options (e.g., enumerating an SDUSD address's
                # access set should not silently fetch a non-SDUSD
                # Central Elementary's CAASPP record).
                opt_code = opt.cds[-7:] if opt.cds and len(opt.cds) >= 7 else None
                oq = score_school(
                    opt.school_name, level,
                    caaspp=caaspp, acgr=acgr, cgr=cgr,
                    caaspp_trend=caaspp_trend,
                    school_code=opt_code,
                )
                if oq.composite is not None and opt.cds:
                    option_qualities[opt.cds] = oq.composite

            # With floor=0 when T1 is uncovered, envelope_score reduces
            # to sum(p_admit * option_quality), i.e. expected-value lift
            # from the access set alone.
            #
            # Honor the docstring contract `envelope_composite ≥ floor`:
            # use max(q.floor, q.composite) as the starting floor so
            # the envelope is never below the guaranteed boundary score.
            # Without this, top-tier schools whose ceiling+trend pull
            # composite below floor (e.g., Torrey Pines: floor=79.5,
            # composite=73.4 because ceiling+trend < floor) produced
            # envelope < floor — directly violating the contract that
            # the household is at least guaranteed the floor via
            # boundary assignment. Floor-only path stays unaffected
            # when q.floor is None or q.composite ≥ q.floor.
            if q is None or q.composite is None:
                floor_for_envelope = 0.0
            elif q.floor is not None:
                floor_for_envelope = max(q.composite, q.floor)
            else:
                floor_for_envelope = q.composite
            per_level_composite[level] = envelope_score(
                floor_for_envelope, opts, option_qualities,
            )

    per_level_trend = {
        "elementary": qE.trend if qE else None,
        "middle":     qM.trend if qM else None,
        "high":       qH.trend if qH else None,
    }

    per_level_ceiling = {
        "elementary": qE.ceiling if qE else None,
        "middle":     qM.ceiling if qM else None,
        "high":       qH.ceiling if qH else None,
    }

    floor_c = _years_weighted(per_level_floor)
    composite_c = _years_weighted(per_level_composite)
    ceiling_c = _years_weighted(per_level_ceiling)
    trend_c = _years_weighted(per_level_trend)

    # Enforce the docstring invariant: envelope_composite ≥ floor.
    # The household is *guaranteed* the floor via boundary assignment;
    # the envelope adds access lift on top. When per-level composite
    # is below floor (ceiling+trend drag the blend below the broad-
    # attainment metric), the access-lift loop above already starts
    # from max(floor, composite) to avoid the violation. This second
    # clamp catches the pubschls-unavailable path (loop skipped — raw
    # q.composite used unchanged) and is a defense-in-depth post-
    # condition. Cost: a single max() call.
    if floor_c is not None and composite_c is not None and composite_c < floor_c:
        composite_c = floor_c

    # Confidence rollup — see `rollup_confidence` for the priority logic.
    confidence = rollup_confidence([aE.confidence, aM.confidence, aH.confidence])

    # J.4 — derive top-HS reachability summary from the HS access set.
    # None when pubschls couldn't be loaded (we have no enumeration to
    # work from); otherwise computed even on uncovered addresses since
    # T4 charter reachability is address-independent. When the §G
    # lottery layer is disabled, hs_options_captured is empty by
    # construction — T2/T3/T4 flags correctly come back False, while
    # T1 stays accurate from the assigned-school path.
    top_hs_access = None
    if pubschls is not None:
        top_hs_access = compute_top_hs_access(aH, hs_options_captured)

    return HouseSchoolScore(
        assigned_E=aE,
        assigned_M=aM,
        assigned_H=aH,
        quality_E=qE,
        quality_M=qM,
        quality_H=qH,
        floor_composite=floor_c,
        envelope_composite=composite_c,
        ceiling_composite=ceiling_c,
        trend_composite=trend_c,
        confidence=confidence,
        top_hs_access=top_hs_access,
    )
