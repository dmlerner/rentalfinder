"""Per-address school access set: boundary T1 + in-district choice T2 + charters T4.

The "access set" is the *envelope* of public schools a household at this
address can plausibly attend, weighted by the probability of admission:

    T1 — boundary-assigned (guaranteed, p_admit = 1.0)
    T2 — in-district choice / open enrollment (capacity-limited)
    T3 — inter-district transfer (not modeled yet; placeholder)
    T4 — public charter via lottery (address-independent within range)

The envelope quality at each level is:

    envelope_score = floor_score
                   + sum_t∈{T2..T4} p_admit_t · max(0, quality_t − floor_score)

Adding optionality never decreases the envelope; better options
contribute proportional to their access probability. T1 is always
the floor — what the household is guaranteed.

Per-district admit probabilities are best-guess defaults. They can be
calibrated later (e.g., scrape per-school waitlist data, prior-year
acceptance rates). The current defaults err conservative.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from src.scoring.schools.charter_classifier import classify_charter
from src.scoring.schools.geom import haversine_mi
from src.scoring.schools.magnet_loader import MagnetDB, load_magnet_db
from src.scoring.schools.pubschls_loader import is_comprehensive, load_pubschls

if TYPE_CHECKING:
    # eligibility.py imports AccessOption from this module, so we can't
    # import its types at runtime without a cycle. TYPE_CHECKING gives
    # the annotations to type checkers without triggering the cycle.
    from src.scoring.schools.eligibility import (  # noqa: F401
        EligibilityDB,
        UserSchoolEligibility,
    )

logger = logging.getLogger(__name__)

Level = Literal["elementary", "middle", "high"]
# `T3_idt` is the placeholder tier for inter-district transfers; the
# enumerator doesn't produce these today (Φ15 will), but top_hs_access.py
# already routes them through the J.4 summary so the literal includes
# the value for type-correctness.
Tier = Literal["T1_assigned", "T2_district", "T3_idt", "T4_charter"]


# ---------------------------------------------------------------------------
# Per-district admission-probability defaults
#
# These reflect the *typical* probability of being admitted to a different
# in-district school via open enrollment / choice. Districts with formal
# choice systems and slack capacity are higher; boundary-locked districts
# are lower. Calibrated by community-known transfer norms; refine later.

_DISTRICT_T2_PADMIT: dict[str, float] = {
    "San Diego Unified":            0.40,  # formal choice + priority points
    "San Dieguito Union High":      0.45,  # open enrollment + CCA/SDA lotteries
    "Poway Unified":                0.20,  # boundary-locked, rare transfers
    "Carlsbad Unified":             0.30,
    "San Marcos Unified":           0.30,
    "Springfield Union":              0.35,
    "Springfield Union High":         0.30,
    "Encinitas Union Elementary":   0.35,
    "Solana Beach Elementary":      0.40,
    "Del Mar Union Elementary":     0.40,
    "Cardiff Elementary":           0.40,
    "Rancho Santa Fe Elementary":   0.50,  # tiny district, low contention
    "Vista Unified":                0.30,
    "Oceanside Unified":            0.30,
    "Valley Center-Pauma Unified":  0.40,
    "Oakdale City Unified":          0.40,
}
_DISTRICT_T2_PADMIT_DEFAULT = 0.25

# Countywide-lottery charters: per-school p_admit override consulted
# ONLY when `charter_classifier.classify_charter(s) == "T4"`, i.e.
# DOC ∈ {00, 02, 03}. Lookup key is the pubschls `school_name` field
# verbatim, so entries that don't match a real pubschls record never
# fire.
#
# Φ5 / workstream C.2 supersedes this stopgap with a curated
# `.school_data_cache/charter_padmit.json` per the §J.2 source-tier
# priority. Until that data is sourced, the dict below is the
# best-guess fallback for the two SDCOE-authorized HTH campuses;
# everything else falls back to `_CHARTER_PADMIT_DEFAULT = 0.15`.
#
# Important caveat: many charters that the plan considers "effectively
# countywide" (the HTH Learning org's 8 SDUSD-authorized campuses,
# Preuss UCSD, Classical Academy) are technically DOC ∈ {52,54,56} and
# would route to T2 by DOC code alone. `charter_classifier._T4_OVERRIDE_CDS`
# is the curated per-CDS override list that forces these to T4 anyway;
# any future "this charter is actually countywide" decision should add
# its CDS there, not add a name to this dict. The dict below is a
# name-keyed p_admit override that piggy-backs on classify_charter's
# T4 decision — it does not by itself control tier membership.
_COUNTYWIDE_CHARTER_PADMIT: dict[str, float] = {
    "High Tech High North County":  0.12,
    "High Tech Middle North County": 0.15,
}
_CHARTER_PADMIT_DEFAULT = 0.15

# Max distance (miles, straight-line) for "reachable" public charters.
# Beyond this the commute disqualifies the option for most families.
_CHARTER_MAX_DISTANCE_MI = 12.0


@dataclass(frozen=True)
class AccessOption:
    """A single school accessible from an address, with admission probability."""

    school_name: str
    cds: str | None
    tier: Tier
    p_admit: float
    distance_mi: float | None
    district_name: str | None
    notes: str = ""


def enumerate_access_set(
    lat: float,
    lon: float,
    assigned_district: str | None,
    level: Level,
    *,
    pubschls: dict | None = None,
    user_eligibility: "UserSchoolEligibility | None" = None,
    eligibility_db: "EligibilityDB | None" = None,
    magnet_db: MagnetDB | None = None,
    assigned_school_name: str | None = None,
    assigned_cds: str | None = None,
) -> list[AccessOption]:
    """Enumerate non-T1 access options for one level at one address.

    Does NOT include T1 (the assigned school). The caller already has
    that; this function adds the T2 + T4 alternatives.

    Args:
        lat, lon: address coordinates (WGS84).
        assigned_district: the boundary-assigned district name; used to
            filter T2 (in-district) options. If None, no T2 candidates
            are produced.
        level: "elementary" | "middle" | "high".
        pubschls: optional pre-loaded pubschls dict (avoids reload).
        user_eligibility: optional per-user eligibility profile. When
            provided alongside `eligibility_db`, structural filters
            (income / first-gen / language) drop ineligible schools and
            the audition-skill discount multiplies audition-required
            p_admits. When omitted, no eligibility logic runs (legacy
            behavior — every charter/magnet stays in the access set).
        eligibility_db: optional pre-loaded EligibilityDB. Lazy-loaded
            from the default cache path when only `user_eligibility` is
            supplied.
        magnet_db: optional pre-loaded MagnetDB. Lazy-loaded from the
            default cache path when None. Pass an empty MagnetDB to
            disable the per-magnet p_admit override path (legacy
            district-default behavior); test harnesses use this to
            inject synthetic curation data.
        assigned_school_name: optional pubschls school_name of the
            T1-assigned school. When provided, the function filters
            this school out of T2 + T4 enumeration so the access_set
            list doesn't list the T1 school as an alternative option.
            Match is exact-string against pubschls's school_name —
            covers schools where SABS and pubschls agree on the
            current name (15 of 16 focus-list HS).
        assigned_cds: optional 14-digit CDS of the T1-assigned school.
            The robust dedup primary — 20 SD-county schools were
            renamed between SABS (2015-16) and current pubschls
            (e.g., SABS "Serra High" is pubschls "Canyon Hills High",
            SABS "Jacumba Middle" is pubschls "Mountain Empire Junior
            High"). For these, the name-string match in
            `assigned_school_name` silently fails — the school
            re-appears in the T2 list under its current name as if it
            were a different school. CDS is stable across renames, so
            the cds-match path catches all 20. Both hints together
            mean a T1 school is dedup'd via either path.

    Returns:
        List of AccessOption sorted by tier then distance.
    """
    if pubschls is None:
        try:
            pubschls = load_pubschls()
        except FileNotFoundError:
            logger.warning(
                "pubschls.txt missing — access_set returning empty (T1 only)."
            )
            return []

    # Φ16 / E — load magnet p_admit overrides once per call. A None
    # passed in defers to the default cache path; an empty MagnetDB
    # disables the override path entirely (legacy district-default
    # behavior). Lazy so non-magnet callers don't pay the load cost.
    if magnet_db is None:
        magnet_db = load_magnet_db()

    options: list[AccessOption] = []

    for s in pubschls.values():
        if s["level"] != level:
            continue
        if not s["school_name"]:
            # Pre-v3 pubschls cache could carry "No Data" placeholder
            # rows for district-aggregate entries; v3+ filters them at
            # parse time. The empty-name guard here remains as defense
            # in depth for any future field that could go blank.
            continue
        # Skip the T1-assigned school — it's surfaced separately by
        # the caller via assigned_H / assigned_M / assigned_E and
        # shouldn't appear as a T2/T4 access "alternative". Without
        # this skip, an in-district school that IS the T1 assignment
        # leaks into the T2 list (envelope_score's max(0, ...) clamp
        # keeps the math correct, but audit logs like TopHSConfList
        # and inspect_school_score show the T1 school as if it were
        # an alternative lottery option — semantically wrong). Most
        # often hits the Φ14-inferred path (e.g., SITE-N's Bonsall HS
        # gets inferred as T1 + appeared as a T2 in-district option).
        if assigned_cds is not None and s.get("cds") == assigned_cds:
            continue
        if assigned_school_name is not None and s.get("school_name") == assigned_school_name:
            continue
        # Skip non-comprehensive schools — see `is_comprehensive` for the
        # full filter set (continuation / alternative / special-ed /
        # independent-study / community-day).
        if not is_comprehensive(s):
            continue

        # Φ3 / C.1 — classify charters by authorizer DOC, not by name:
        #   DOC ∈ {00, 02, 03}      → T4_charter (countywide lottery)
        #   DOC ∈ {52, 54, 56}      → T2 in-district charter (falls through
        #                             to the T2 branch below; the district
        #                             match still gates eligibility).
        #   ALSO: classify_charter consults `_T4_OVERRIDE_CDS` first, so
        #   well-known countywide-lottery charters whose DOC says
        #   district-authorized (HTH Learning's 8 SDUSD-authorized
        #   campuses, Preuss UCSD, Classical Academy's 2 Springfield-
        #   authorized campuses) route to T4 here despite their doc
        #   code. See charter_classifier.py for the override list.
        # Non-charter schools route directly to the T2 branch.
        charter_tier = classify_charter(s) if s.get("charter") else None

        # Defer haversine until after we know which branch needs it. T4
        # always needs it (for the commute cap); T2 only needs it after
        # the district match passes (otherwise the school is filtered
        # out regardless of distance). Pre-this-optimization haversine
        # fired for every school at the level — 228 calls per
        # enumerate_access_set on the v4.1 enumerator. Now ~30 calls
        # per pass on a typical SD-county address (T4 inventory size
        # plus the assigned district's in-district options).
        if charter_tier == "T4":
            s_lat, s_lon = s.get("lat"), s.get("lon")
            if s_lat is None or s_lon is None:
                continue
            dist = haversine_mi(lat, lon, s_lat, s_lon)
            if dist > _CHARTER_MAX_DISTANCE_MI:
                continue
            p = _COUNTYWIDE_CHARTER_PADMIT.get(s["school_name"], _CHARTER_PADMIT_DEFAULT)
            if p <= 0:
                continue
            options.append(AccessOption(
                school_name=s["school_name"],
                cds=s["cds"],
                tier="T4_charter",
                p_admit=p,
                distance_mi=dist,
                district_name=s["district_name"],
                notes="countywide charter (lottery)",
            ))
            continue

        # Charters not classifiable (unknown DOC) are excluded — the
        # classifier already logged a warning. Non-charter schools fall
        # straight into the T2 branch.
        if s.get("charter") and charter_tier is None:
            continue

        # T2 — in-district open enrollment / choice (covers both non-
        # charter in-district options and T2 district-authorized charters).
        if not assigned_district:
            continue
        if s["district_name"] != assigned_district:
            continue
        # Now we know this school is in-district — compute the haversine
        # for the 8-mile commute filter + the AccessOption's
        # distance_mi field. (Schools missing lat/lon stay in the option
        # set with distance_mi=None; the 8-mi filter passes them through
        # since we can't measure them, matching pre-optimization behavior.)
        s_lat, s_lon = s.get("lat"), s.get("lon")
        dist = None
        if s_lat is not None and s_lon is not None:
            dist = haversine_mi(lat, lon, s_lat, s_lon)
        # Skip schools more than 8 miles from the address — even
        # in-district, that's an unrealistic commute for K-12. The T1
        # dedup happens up at the loop head via `assigned_school_name`
        # so it doesn't need to be repeated here.
        if dist is not None and dist > 8.0:
            continue
        p = _DISTRICT_T2_PADMIT.get(assigned_district, _DISTRICT_T2_PADMIT_DEFAULT)
        notes = (
            "in-district charter (lottery)"
            if charter_tier == "T2"
            else "in-district open enrollment / choice"
        )
        # Φ16 / E — magnet p_admit override. If the school is flagged
        # `magnet=True` AND has a curated entry, the override replaces
        # the district default. This is the quantitative-odds path;
        # J.3 (Φ8) handles structural / audition discounts downstream.
        if s.get("magnet"):
            mag = magnet_db.lookup(s["cds"])
            if mag is not None:
                p = mag.p_admit
                notes = f"{notes}; magnet (override p_admit={mag.p_admit:.2f})"
            else:
                notes = f"{notes}; magnet (no override — district default applied)"
        options.append(AccessOption(
            school_name=s["school_name"],
            cds=s["cds"],
            tier="T2_district",
            p_admit=p,
            distance_mi=dist,
            district_name=s["district_name"],
            notes=notes,
        ))

    options.sort(key=lambda o: (o.tier, o.distance_mi if o.distance_mi is not None else 9999))

    # Φ8 / J.3 — apply eligibility filters when the caller threads them
    # through. The legacy path (no user_eligibility) is preserved so
    # callers that don't care about per-user gating get the unfiltered
    # set, which is the pre-Φ8 behavior.
    if user_eligibility is not None:
        # Local import to avoid a circular import at module load — the
        # eligibility module depends on AccessOption from this module.
        from src.scoring.schools.eligibility import (
            apply_eligibility,
            load_eligibility_db,
        )

        db = eligibility_db if eligibility_db is not None else load_eligibility_db()
        options = apply_eligibility(options, db, user_eligibility)

    return options


def envelope_score(
    floor_score: float,
    options: list[AccessOption],
    option_qualities: dict[str, float | None],
) -> float:
    """Compute envelope score given the floor + the access set.

    envelope = floor + Σ p_admit · max(0, option_quality − floor)

    Each option contributes proportional to its admission probability
    and the *excess* of its quality over the assigned (floor) score.
    Options worse than the floor add nothing. Options never *reduce*
    the envelope.

    Args:
        floor_score: 0-100 score of the assigned (T1) school.
        options: list of AccessOption from enumerate_access_set().
        option_qualities: {cds: quality_score_0_100} — caller scores
            each option's school and passes the lookup. Missing
            options are skipped.

    Returns:
        Envelope score in [floor_score, 100].
    """
    envelope = floor_score
    for opt in options:
        q = option_qualities.get(opt.cds) if opt.cds else None
        if q is None or q <= floor_score:
            continue
        envelope += opt.p_admit * (q - floor_score)
    # Clamp to [floor, 100]
    return max(floor_score, min(100.0, envelope))
