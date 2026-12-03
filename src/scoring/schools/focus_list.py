"""Canonical top-HS focus list (v4.1 §Conceptual reference).

22 schools that the lottery-layer fidelity work calibrates: 16
comprehensive HS with T1 attendance boundaries + 5 countywide charters
+ 1 district-internal charter (Del Lago). One source-of-truth so the
template generator, J.4 reachability fields, J.5 sentinel test, and
any future workstream all key on the same list.

Inclusion rule (per the plan §Conceptual reference): HS with
`quality.composite ≥ 65` (17 schools post-2026-05-18 refresh),
plus the two strongest comprehensive-charter T4 ceiling options
(Classical Academy High at 57, Del Lago at 59), plus three
borderline cases at composite 64 (Carlsbad HS, Rancho Bernardo HS,
University City HS) — all per the v4.1 canonical table.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from src.scoring.schools.name_normalizer import normalize_school_name as _normalize


@dataclass(frozen=True)
class FocusListSchool:
    """One row of the canonical 22-school focus list.

    `tiers` is the set of access tiers this school participates in:
    - "T1": has a published attendance boundary (zoned residents enter
      at p_admit = 1.0).
    - "T2": in-district lottery / school choice for non-zoned residents
      of the same district.
    - "T3": inter-district transfer (IDT) into this school from outside
      the district.
    - "T4": countywide charter lottery (address-independent).
    """

    school_name: str
    district_name: str
    composite: int
    tiers: frozenset[str] = field(default_factory=frozenset)
    eligibility_filter: str = ""
    note: str = ""

    @property
    def has_t1(self) -> bool:
        return "T1" in self.tiers

    @property
    def has_t4(self) -> bool:
        return "T4" in self.tiers


# Composite integers below are rounded `quality.score_school(...).composite`
# values as of 2026-05-18, computed via the production school_code path
# (see `house._resolve_assigned_cds` and the strict-when-code-supplied
# lookups in caaspp/acgr/cgr loaders). Post-2026-05-18 refresh, integers
# reflect data after the CAASPP same-name multi-district fix (cfc8e0b),
# the CGR rename-drift code-only sweep (ee1af03), the ACGR code-strict
# alignment (cc614eb), the EILName-first pubschls level inference
# (f72c156), and the envelope >= floor invariant (9d36b27). Schools
# with significant deltas vs the pre-refresh values: HTH Liberty
# (+4 because rename-drift had its CGR record blocked pre-fix),
# La Jolla / Coronado / Rancho Bernardo (-4 each — composite was
# inflated by ceiling/trend before the envelope clamp was honored at
# the per-level layer). All within the test_focus_list.py drift
# tolerance of 5 points pre-refresh, but the refresh keeps the
# documentation aligned with reality post-fixes.
#
# The integers are documentation / reference only — no code reads
# `.composite` from a FocusListSchool entry; the dynamic composite
# from `quality.score_school` is the load-bearing score. Refresh when
# CDE publishes new CAASPP/ACGR/CGR releases (annual refresh runbook
# §1.4) or after substantive scoring-pipeline changes that shift
# composites meaningfully.
FOCUS_LIST: tuple[FocusListSchool, ...] = (
    FocusListSchool("Canyon Crest Academy",                  "San Dieguito Union High",   79, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Del Norte High",                        "Poway Unified",              75, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Scripps Ranch High",                    "San Diego Unified",          75, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Torrey Pines High",                     "San Dieguito Union High",   73, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Westview High",                         "Poway Unified",              73, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Preuss School UCSD",                    "San Diego Unified",          72, frozenset({"T4"}),       eligibility_filter="income + first-gen"),
    # Liberty Station HTH is the original (1999) campus, doc=54 in
    # pubschls — SDUSD-authorized despite running a countywide lottery
    # like its SDCOE-authorized siblings. `charter_classifier._T4_OVERRIDE_CDS`
    # routes it to T4 anyway. `district_name` here mirrors pubschls (the
    # authorizer), not the lottery's geographic scope.
    FocusListSchool("High Tech High",                        "San Diego Unified",          71, frozenset({"T4"})),
    FocusListSchool("High Tech High North County",           "San Diego County Office of Education", 70, frozenset({"T4"})),
    FocusListSchool("La Jolla High",                         "San Diego Unified",          70, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Sage Creek High",                       "Carlsbad Unified",           69, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("La Costa Canyon High",                  "San Dieguito Union High",   68, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Coronado High",                         "Coronado Unified",           66, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("High Tech High Chula Vista",            "San Diego County Office of Education", 66, frozenset({"T4"})),
    FocusListSchool("Olympian High",                         "Sweetwater Union High",      66, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Eastlake High",                         "Sweetwater Union High",      65, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Mission Vista High",                    "Vista Unified",              65, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Mt. Carmel High",                       "Poway Unified",              65, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Carlsbad High",                         "Carlsbad Unified",           64, frozenset({"T1", "T2", "T3"}), note="borderline"),
    FocusListSchool("Rancho Bernardo High",                  "Poway Unified",              64, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("University City High",                  "San Diego Unified",          64, frozenset({"T1", "T2", "T3"})),
    FocusListSchool("Del Lago Academy - Campus of Applied Science", "Springfield Union High", 59, frozenset({"T2", "T3"})),
    # Pubschls names the HS campus "Classical Academy High" (CDS
    # 37681060111195); the bare "Classical Academy" name in pubschls
    # is the K-5 ES campus. Use the HS-canonical name so audit logs
    # (and `entry.school_name` consumers) display the right school.
    # The shared normalizer collapses both forms to "classical" so the
    # `is_focus_list_hs("Classical Academy")` legacy contract still
    # holds — see tests/unit/test_focus_list.py.
    # `district_name` is Springfield Union High (doc=56 in pubschls);
    # `_T4_OVERRIDE_CDS` promotes it to T4 because the lottery is
    # countywide despite the district-authorized DOC.
    FocusListSchool("Classical Academy High",                "Springfield Union High",       57, frozenset({"T4"})),
)


# Normalized-name set (lowercased, trailing " high"/"high school" stripped)
# for fuzzy membership checks against pubschls / SABS school_name strings.
# Delegates to the shared normalizer so caaspp / acgr / focus-list lookups
# all collide on the same key (DRY).
FOCUS_LIST_NORMALIZED: frozenset[str] = frozenset(
    _normalize(s.school_name) for s in FOCUS_LIST
)

FOCUS_LIST_BY_NAME: dict[str, FocusListSchool] = {
    s.school_name: s for s in FOCUS_LIST
}

# Lookup by normalized name — handles "La Jolla High" vs "La Jolla High School"
# and the SABS-emitted "Del Norte High" (no suffix variation).
FOCUS_LIST_BY_NORMALIZED: dict[str, FocusListSchool] = {
    _normalize(s.school_name): s for s in FOCUS_LIST
}


# Level markers we reject before focus-list membership lookup. The shared
# normalizer strips " elementary" / " middle" / " high" uniformly, so
# without this guard `is_focus_list_hs("La Jolla Elementary")` would
# return True (collides with "La Jolla High"'s normalized form
# "la jolla"). Today's callers in `top_hs_access.compute_top_hs_access`
# already level-filter upstream, but new callers shouldn't have to.
_NON_HS_LEVEL_MARKERS: tuple[str, ...] = (
    " elementary school",
    " middle school",
    " elementary",
    " middle",
)


def _is_non_hs_name(school_name: str) -> bool:
    """True if the school name carries an explicit non-HS level marker."""
    s = school_name.strip().lower()
    return any(s.endswith(m) for m in _NON_HS_LEVEL_MARKERS)


def is_focus_list_hs(school_name: str | None) -> bool:
    """True if the school is in the canonical v4.1 top-HS focus list.

    Rejects inputs whose original form explicitly carries a non-HS
    level marker ("Elementary" / "Middle"), since the shared normalizer
    collapses those into the same stem as the HS-named entry — see
    `_NON_HS_LEVEL_MARKERS` above for the failure mode this guards.
    """
    if not school_name:
        return False
    if _is_non_hs_name(school_name):
        return False
    return _normalize(school_name) in FOCUS_LIST_BY_NORMALIZED


def get_focus_list_entry(school_name: str | None) -> FocusListSchool | None:
    """Return the FocusListSchool entry for this name, or None.

    Same non-HS-level-marker guard as `is_focus_list_hs` — an explicit
    Elementary / Middle name is never a focus-list (top-HS) entry, no
    matter how the normalizer collapses it.
    """
    if not school_name:
        return None
    if _is_non_hs_name(school_name):
        return None
    return FOCUS_LIST_BY_NORMALIZED.get(_normalize(school_name))
