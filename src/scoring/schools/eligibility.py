"""School-eligibility filters (Φ8 / workstream J.3).

Two fundamentally different filter classes operate on the access set:

    Structural (binary, self-attestable, deterministic)
        - requires_income_restriction   — Preuss-class FRL-eligibility gate
        - requires_first_gen_college    — Preuss parental-education gate
        - requires_language_proficiency — immersion-program language gate

        For structural filters: if `requires_X` is true and the user is
        not X-eligible, the school is **dropped from the access set
        entirely**. No envelope contribution. This is the v4.1 spec
        from §J.3 ("Structural vs skill-gated eligibility").

    Skill-gated (probabilistic, not self-knowable)
        - requires_audition             — CoSA / SDSCPA audition gate

        For skill-gated filters: the school stays in the access set,
        but its calibrated `p_admit` is **multiplied by an audition
        skill discount** representing the user's read on whether their
        child will clear the audition. Default discount is the
        population base rate (0.25 in v4.1) for future-kids buyers —
        explicitly not 0.5 ("coin flip"), which would over-count
        envelope lift by ~2× for buyers with no current information.

`has_sibling_priority` is informational metadata only — it does not
modify `p_admit` and does not filter the school. Surfaced for user
awareness per the §Conceptual reference v4.1 clarification.

The eligibility data is hand-curated in
`.school_data_cache/school_eligibility.json` and
`.school_data_cache/audition_base_rates.json`. Both files are small
and version-controlled in the cache directory; refresh annually as
charter petitions / district magnet rules change.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from src.scoring.schools.access_set import AccessOption

logger = logging.getLogger(__name__)

DEFAULT_AUDITION_DISCOUNT = 0.25

_DEFAULT_ELIGIBILITY_PATH = Path(".school_data_cache/school_eligibility.json")
_DEFAULT_AUDITION_RATES_PATH = Path(".school_data_cache/audition_base_rates.json")


@dataclass(frozen=True)
class SchoolEligibility:
    """Per-school eligibility flags from the curated data file.

    All fields default to False so a school with no entry in the
    eligibility file is treated as "no restrictions, no audition" —
    i.e., the access set keeps it untouched.
    """

    school_name: str
    cds: str | None = None
    requires_income_restriction: bool = False
    requires_first_gen_college: bool = False
    requires_audition: bool = False
    requires_language_proficiency: bool = False
    has_sibling_priority: bool = False
    citation: str = ""

    @property
    def has_any_structural_filter(self) -> bool:
        """True if any structural (binary) filter applies."""
        return (
            self.requires_income_restriction
            or self.requires_first_gen_college
            or self.requires_language_proficiency
        )


@dataclass(frozen=True)
class UserSchoolEligibility:
    """User-side eligibility profile.

    Threaded through `enumerate_access_set` to apply the J.3 filter
    logic per-listing. Pulled from `UserConfig.school_eligibility` and
    populated from the YAML `school_scoring.eligibility` block.

    `audition_skill_discount` semantics (v4.1):
        = 1.0  — strong portfolio; audition near-certain
        = 0.25 — no-information prior (v4.1 default; population base rate)
        = 0.0  — affirmatively decided audition track is out

    The dataclass clamps audition_skill_discount to [0.0, 1.0] in
    __post_init__ as defense-in-depth — user_config.py's
    _clamp_audition_discount catches values at the YAML/DB load
    paths, but direct construction (e.g. in tests, or by future
    callers that bypass the helper) would silently inflate p_admit
    contributions without this clamp.
    """

    income_restricted_eligible: bool = False
    first_gen_college_eligible: bool = False
    language_immersion_eligible: bool = True
    audition_skill_discount: float = DEFAULT_AUDITION_DISCOUNT

    def __post_init__(self):
        # Frozen dataclass requires object.__setattr__ for self-mutation.
        # Clamp + warn for out-of-range discount values. NaN-safe.
        v = self.audition_skill_discount
        try:
            v_float = float(v)
        except (TypeError, ValueError):
            logger.warning(
                "UserSchoolEligibility.audition_skill_discount=%r non-numeric; "
                "falling back to %.2f",
                v, DEFAULT_AUDITION_DISCOUNT,
            )
            object.__setattr__(self, "audition_skill_discount", DEFAULT_AUDITION_DISCOUNT)
            return
        # NaN check (NaN != NaN, so any comparison fails — clamp to default).
        if v_float != v_float:
            logger.warning(
                "UserSchoolEligibility.audition_skill_discount is NaN; "
                "falling back to %.2f",
                DEFAULT_AUDITION_DISCOUNT,
            )
            object.__setattr__(self, "audition_skill_discount", DEFAULT_AUDITION_DISCOUNT)
            return
        if v_float < 0.0:
            logger.warning(
                "UserSchoolEligibility.audition_skill_discount=%.3f below "
                "valid range [0, 1]; clamped to 0.0", v_float,
            )
            object.__setattr__(self, "audition_skill_discount", 0.0)
        elif v_float > 1.0:
            logger.warning(
                "UserSchoolEligibility.audition_skill_discount=%.3f above "
                "valid range [0, 1]; clamped to 1.0", v_float,
            )
            object.__setattr__(self, "audition_skill_discount", 1.0)
        # In-range int values (e.g. literal 1) are kept as-is — Python's
        # int * float math produces the same downstream p_admit as
        # float * float, so coercion isn't load-bearing.


@dataclass(frozen=True)
class EligibilityDB:
    """Loaded eligibility-curation data.

    Two keying strategies:
        - by_cds: 14-digit CDS code → SchoolEligibility
        - by_name: exact school_name → SchoolEligibility
                   used for programs without a distinct CDS (e.g., CoSA
                   inside Coronado HS) or for schools whose CDS has
                   shifted across pubschls revisions.

    audition_base_rates / audition_global_default are LOADED from the
    `audition_base_rates.json` curation file but NOT consumed by
    `apply_eligibility` yet. Today the user-supplied
    `UserSchoolEligibility.audition_skill_discount` drives every
    audition multiplier (and its default 0.25 already approximates the
    population mean per plan §J.3). The per-school override path is a
    planned refinement: the spec language ("CoSA and SDSCPA may
    differ") implies a future apply_eligibility extension that picks
    `audition_base_rates[school_name]` when the user hasn't supplied an
    explicit per-school override. Until that's wired, the fields keep
    the data file's curation visible at the dataclass level so the
    refinement is a one-line consumer change, not a data-pipeline
    refactor.
    """

    by_cds: dict[str, SchoolEligibility] = field(default_factory=dict)
    by_name: dict[str, SchoolEligibility] = field(default_factory=dict)
    audition_base_rates: dict[str, float] = field(default_factory=dict)
    audition_global_default: float = DEFAULT_AUDITION_DISCOUNT

    def lookup(self, cds: str | None, school_name: str | None) -> SchoolEligibility | None:
        """Look up eligibility by CDS first, then exact name. Returns None when absent."""
        if cds and cds in self.by_cds:
            return self.by_cds[cds]
        if school_name and school_name in self.by_name:
            return self.by_name[school_name]
        return None


def _parse_eligibility_entry(name: str, cds: str | None, raw: dict) -> SchoolEligibility:
    return SchoolEligibility(
        school_name=raw.get("school_name", name),
        cds=cds,
        requires_income_restriction=bool(raw.get("requires_income_restriction", False)),
        requires_first_gen_college=bool(raw.get("requires_first_gen_college", False)),
        requires_audition=bool(raw.get("requires_audition", False)),
        requires_language_proficiency=bool(raw.get("requires_language_proficiency", False)),
        has_sibling_priority=bool(raw.get("has_sibling_priority", False)),
        citation=str(raw.get("citation", "")),
    )


@lru_cache(maxsize=4)
def load_eligibility_db(
    eligibility_path: Path = _DEFAULT_ELIGIBILITY_PATH,
    audition_rates_path: Path = _DEFAULT_AUDITION_RATES_PATH,
) -> EligibilityDB:
    """Load the curated eligibility + audition-base-rate data files.

    @lru_cache pins the parsed DB in memory for the process lifetime —
    score_house calls this once per listing (via the user_eligibility
    code path); pre-cache meant a fresh JSON-parse per listing.
    EligibilityDB is frozen so cache reuse is safe.

    A missing file is logged at info level (not an error) and produces an
    empty DB — the access set then behaves as if every school has no
    eligibility restrictions. This is the no-curation fallback that
    keeps the rest of the pipeline working when running on a fresh
    checkout before the data files are populated.
    """
    by_cds: dict[str, SchoolEligibility] = {}
    by_name: dict[str, SchoolEligibility] = {}
    if eligibility_path.exists():
        with open(eligibility_path) as f:
            data = json.load(f)
        for cds, raw in (data.get("by_cds") or {}).items():
            by_cds[cds] = _parse_eligibility_entry(raw.get("school_name", cds), cds, raw)
        for name, raw in (data.get("by_name") or {}).items():
            by_name[name] = _parse_eligibility_entry(name, None, raw)
    else:
        logger.info(
            "Eligibility curation file missing (%s); access set runs unfiltered.",
            eligibility_path,
        )

    audition_rates: dict[str, float] = {}
    audition_global = DEFAULT_AUDITION_DISCOUNT
    if audition_rates_path.exists():
        with open(audition_rates_path) as f:
            data = json.load(f)
        if "_global_default" in data:
            audition_global = float(data["_global_default"])
        for name, rate in (data.get("by_name") or {}).items():
            audition_rates[name] = float(rate)
    else:
        logger.info(
            "Audition base-rates file missing (%s); using global default %.2f.",
            audition_rates_path,
            DEFAULT_AUDITION_DISCOUNT,
        )

    return EligibilityDB(
        by_cds=by_cds,
        by_name=by_name,
        audition_base_rates=audition_rates,
        audition_global_default=audition_global,
    )


def apply_eligibility(
    options: list[AccessOption],
    db: EligibilityDB,
    user: UserSchoolEligibility,
) -> list[AccessOption]:
    """Filter + discount an access-set list per the user's eligibility profile.

    Pipeline order (v4.1 §J.3):
      1. Drop structural-fail schools (income / first-gen / language).
      2. For audition-required schools that survive, multiply
         `p_admit` by the user's audition_skill_discount.
      3. Sibling priority is metadata only — surfaced via notes but
         no p_admit or filter effect.

    Args:
        options: AccessOption list from `enumerate_access_set` (T2/T4
            entries; T1 floor is not part of this set).
        db: loaded EligibilityDB.
        user: per-user eligibility profile.

    Returns:
        New list (input is not mutated). Order is preserved across
        filter + discount steps.
    """
    out: list[AccessOption] = []
    for opt in options:
        elig = db.lookup(opt.cds, opt.school_name)
        if elig is None:
            out.append(opt)
            continue

        # Structural filters — drop the school entirely on any failure.
        if elig.requires_income_restriction and not user.income_restricted_eligible:
            logger.debug(
                "eligibility: dropping %s — requires_income_restriction (user not eligible)",
                opt.school_name,
            )
            continue
        if elig.requires_first_gen_college and not user.first_gen_college_eligible:
            logger.debug(
                "eligibility: dropping %s — requires_first_gen_college (user not eligible)",
                opt.school_name,
            )
            continue
        if elig.requires_language_proficiency and not user.language_immersion_eligible:
            logger.debug(
                "eligibility: dropping %s — requires_language_proficiency (user not eligible)",
                opt.school_name,
            )
            continue

        # Skill-gated audition filter — discount p_admit, do NOT drop.
        if elig.requires_audition:
            new_p = opt.p_admit * user.audition_skill_discount
            note = (
                f"{opt.notes}; audition-discounted "
                f"(discount={user.audition_skill_discount:.2f})"
            ).lstrip("; ")
            opt = replace(opt, p_admit=new_p, notes=note)

        # Sibling priority — metadata only. Surface a note so audit
        # columns can show it; no scoring impact (v4.1 supersede of v4).
        if elig.has_sibling_priority:
            note = f"{opt.notes}; sibling-priority".lstrip("; ")
            opt = replace(opt, notes=note)

        out.append(opt)
    return out
