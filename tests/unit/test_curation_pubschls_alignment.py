"""Cross-data audit: curated JSONs align with pubschls.txt.

Three curation files key on CDS:
  - .school_data_cache/magnet_padmit.json    (Φ16)
  - .school_data_cache/school_eligibility.json (Φ8 / J.3 — by_cds section)

For each, the curated CDS must:
  1. Exist in pubschls.txt (else the curation entry is dead — the
     access set never sees the CDS so the override never fires).
  2. Have a matching school_name in pubschls (defense-in-depth so the
     by_name fallback path stays accurate even if the by_cds path
     primary lookup ever needs debugging).

For magnet_padmit.json specifically, pubschls must additionally flag
the school as `magnet=True` — access_set only consults magnet_db
when s["magnet"] is truthy, so a curated entry for a school pubschls
says isn't a magnet would silently never fire.

The eligibility by_name entries (for programs without their own CDS,
e.g. CoSA inside Coronado HS) are intentionally not audited here —
they're the documented fallback path.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

MAGNET_PATH = Path(".school_data_cache/magnet_padmit.json")
ELIGIBILITY_PATH = Path(".school_data_cache/school_eligibility.json")


@pytest.fixture(scope="module")
def pubschls():
    try:
        from src.scoring.schools.pubschls_loader import load_pubschls
        return load_pubschls()
    except FileNotFoundError:
        pytest.skip("pubschls not on disk")


@pytest.fixture(scope="module")
def magnet():
    if not MAGNET_PATH.exists():
        pytest.skip(f"{MAGNET_PATH} missing")
    return json.loads(MAGNET_PATH.read_text())


@pytest.fixture(scope="module")
def eligibility():
    if not ELIGIBILITY_PATH.exists():
        pytest.skip(f"{ELIGIBILITY_PATH} missing")
    return json.loads(ELIGIBILITY_PATH.read_text())


class TestMagnetPubschlsAlignment:
    def test_every_cds_exists_in_pubschls(self, magnet, pubschls):
        missing = [
            (cds, e.get("school_name"))
            for cds, e in magnet.get("by_cds", {}).items()
            if cds not in pubschls
        ]
        assert not missing, (
            "These magnet_padmit by_cds entries reference CDSes that "
            "don't exist in pubschls — the access set never sees them "
            "so the curated override never fires:\n"
            + "\n".join(f"  {cds}  {name}" for cds, name in missing)
        )

    def test_every_curated_magnet_is_flagged_magnet_in_pubschls(self, magnet, pubschls):
        """access_set only consults magnet_db when s['magnet'] is truthy."""
        not_magnet = []
        for cds, e in magnet.get("by_cds", {}).items():
            s = pubschls.get(cds)
            if s is None:
                continue  # caught by previous test
            if not s.get("magnet"):
                not_magnet.append((cds, e.get("school_name"), s.get("school_name")))
        assert not not_magnet, (
            "These magnet_padmit entries are for CDSes that pubschls "
            "doesn't flag magnet=True — access_set's magnet-override "
            "path is gated on s['magnet'], so the curated p_admit never "
            "fires:\n"
            + "\n".join(
                f"  {cds}  curated={cn!r}  pubschls={pn!r}"
                for cds, cn, pn in not_magnet
            )
        )

    def test_magnet_school_names_match_pubschls(self, magnet, pubschls):
        """Belt-and-suspenders: curated name should match pubschls so any
        future name-based lookup also works."""
        mismatch = []
        for cds, e in magnet.get("by_cds", {}).items():
            s = pubschls.get(cds)
            if s is None:
                continue
            curated = e.get("school_name")
            pubschls_name = s.get("school_name")
            if curated != pubschls_name:
                mismatch.append((cds, curated, pubschls_name))
        assert not mismatch, (
            "Curated magnet school_name doesn't match pubschls — CDS "
            "lookup still works, but the name divergence makes audit "
            "logs confusing:\n"
            + "\n".join(
                f"  {cds}  curated={cn!r}  pubschls={pn!r}"
                for cds, cn, pn in mismatch
            )
        )

    def test_every_pubschls_magnet_has_curated_padmit(self, magnet, pubschls):
        """Inverse audit (companion to test_every_cds_exists_in_pubschls):
        every school flagged `magnet=True` in pubschls must have a
        curated entry in magnet_padmit. Without it, access_set falls
        back to the district default p_admit (e.g. SDUSD's 0.40),
        silently over-crediting a high-demand magnet that may actually
        have an acceptance rate of 0.10 or lower.

        This audit catches the failure mode where a new magnet school
        is added to pubschls (via CDE refresh) but the matching
        curated p_admit override never gets added — the access set
        keeps surfacing the school but at the wrong odds, silently."""
        curated_cds = set(magnet.get("by_cds", {}).keys())
        missing_curation = []
        for cds, rec in pubschls.items():
            if not rec.get("magnet"):
                continue
            if cds not in curated_cds:
                missing_curation.append(
                    (cds, rec.get("school_name"), rec.get("district_name"))
                )
        assert not missing_curation, (
            f"{len(missing_curation)} magnet-flagged school(s) in "
            f"pubschls have NO curated p_admit override — access_set "
            f"falls back to district default for these schools, "
            f"over-crediting them. Add an entry to magnet_padmit.json "
            f"or remove the magnet flag from pubschls:\n"
            + "\n".join(
                f"  {cds}  {name}  ({district})"
                for cds, name, district in missing_curation
            )
        )


class TestEligibilityByCdsAlignment:
    def test_every_cds_exists_in_pubschls(self, eligibility, pubschls):
        missing = [
            (cds, e.get("school_name"))
            for cds, e in eligibility.get("by_cds", {}).items()
            if cds not in pubschls
        ]
        assert not missing, (
            "These eligibility by_cds entries reference CDSes that "
            "don't exist in pubschls — apply_eligibility never finds "
            "them via the primary CDS lookup:\n"
            + "\n".join(f"  {cds}  {name}" for cds, name in missing)
        )

    def test_eligibility_school_names_match_pubschls(self, eligibility, pubschls):
        mismatch = []
        for cds, e in eligibility.get("by_cds", {}).items():
            s = pubschls.get(cds)
            if s is None:
                continue
            curated = e.get("school_name")
            pubschls_name = s.get("school_name")
            if curated != pubschls_name:
                mismatch.append((cds, curated, pubschls_name))
        assert not mismatch, (
            "Curated eligibility school_name doesn't match pubschls. "
            "The by_cds lookup still works, but the by_name fallback "
            "(used when CDS shifts across pubschls revisions) won't "
            "resolve:\n"
            + "\n".join(
                f"  {cds}  curated={cn!r}  pubschls={pn!r}"
                for cds, cn, pn in mismatch
            )
        )


# Schools whose names intentionally don't match pubschls — they're
# program-within-a-school entries with no separate pubschls CDS.
# Currently just CoSA (the Coronado School of the Arts magnet program
# inside Coronado High). When Φ8 extensions add multi-track audition
# discounts they'd consume these via a different code path.
_PROGRAM_NOT_SCHOOL_ALLOWLIST = frozenset({
    "Coronado School of the Arts",
})


@pytest.fixture(scope="module")
def audition_base_rates():
    path = Path(".school_data_cache/audition_base_rates.json")
    if not path.exists():
        pytest.skip(f"{path} missing")
    return json.loads(path.read_text())


class TestEligibilityByNameAlignment:
    """The by_name section of school_eligibility.json is the fallback
    lookup path (used when CDS shifts across pubschls revisions). For
    the fallback to actually resolve, the by_name keys MUST match
    pubschls's school_name field exactly. Program-within-a-school
    entries that have no separate pubschls row (CoSA) are allowlisted.
    """

    def test_every_by_name_key_matches_pubschls(self, eligibility, pubschls):
        all_pubschls_names = {s["school_name"] for s in pubschls.values() if s.get("school_name")}
        missing = []
        for name in eligibility.get("by_name", {}):
            if name in _PROGRAM_NOT_SCHOOL_ALLOWLIST:
                continue
            if name not in all_pubschls_names:
                missing.append(name)
        assert not missing, (
            "These eligibility by_name keys don't match any pubschls "
            "school_name. The by_name fallback path will never resolve "
            "against access_set entries (which key on pubschls names):\n"
            + "\n".join(f"  {n!r}" for n in missing)
            + f"\n(allowlist for program-within-a-school: {sorted(_PROGRAM_NOT_SCHOOL_ALLOWLIST)})"
        )


class TestAuditionBaseRatesAlignment:
    """audition_base_rates.json by_name keys must match pubschls or the
    program-not-school allowlist, for the same reason as the eligibility
    by_name section: the future Φ5 consumer reads opt.school_name from
    pubschls-derived access_set entries.
    """

    def test_every_by_name_key_matches_pubschls(self, audition_base_rates, pubschls):
        all_pubschls_names = {s["school_name"] for s in pubschls.values() if s.get("school_name")}
        missing = []
        for name in audition_base_rates.get("by_name", {}):
            if name in _PROGRAM_NOT_SCHOOL_ALLOWLIST:
                continue
            if name not in all_pubschls_names:
                missing.append(name)
        assert not missing, (
            "These audition_base_rates by_name keys don't match any "
            "pubschls school_name. When Φ5 wires the per-school audition "
            "discount path, opt.school_name (from pubschls-derived "
            "access_set entries) will never match these keys:\n"
            + "\n".join(f"  {n!r}" for n in missing)
            + f"\n(allowlist for program-within-a-school: {sorted(_PROGRAM_NOT_SCHOOL_ALLOWLIST)})"
        )

    def test_global_default_is_in_valid_range(self, audition_base_rates):
        gd = audition_base_rates.get("_global_default")
        assert gd is not None, "audition_base_rates missing _global_default"
        assert 0.0 <= float(gd) <= 1.0, (
            f"_global_default {gd!r} outside [0, 1] — the discount is a "
            f"probability multiplier and must be in that range"
        )

    def test_every_by_name_rate_is_in_valid_range(self, audition_base_rates):
        out_of_range = []
        for name, rate in audition_base_rates.get("by_name", {}).items():
            try:
                v = float(rate)
            except (TypeError, ValueError):
                out_of_range.append((name, rate, "non-numeric"))
                continue
            if v < 0.0 or v > 1.0:
                out_of_range.append((name, rate, "out-of-range"))
        assert not out_of_range, (
            "Per-school audition base rates outside [0, 1]:\n"
            + "\n".join(f"  {n!r} = {r!r} ({why})" for n, r, why in out_of_range)
        )

    def test_every_audition_required_school_has_curated_rate(
        self, audition_base_rates, eligibility
    ):
        """Inverse audit: every school flagged `requires_audition=True`
        in school_eligibility.json should have a curated per-school
        base rate in audition_base_rates.by_name. Missing entries fall
        back to `_global_default` (0.25) — not a current bug since
        audition_base_rates isn't consumed by apply_eligibility yet
        (the Φ5 wiring is a planned refinement, see
        EligibilityDB docstring), but it WILL be when that lands.

        Adding the audit now means a new audition-required school
        gets caught at the eligibility-curation step, not later when
        Φ5 silently routes everyone to the global default.

        Today's curation: CoSA, San Diego SCPA, CPMA — all three
        audition-required schools have per-school rates."""
        # All audition-required schools, by name across both eligibility maps
        audition_req: set[str] = set()
        for e in eligibility.get("by_cds", {}).values():
            if e.get("requires_audition") and e.get("school_name"):
                audition_req.add(e["school_name"])
        for name, e in eligibility.get("by_name", {}).items():
            if e.get("requires_audition"):
                audition_req.add(name)

        rated = set(audition_base_rates.get("by_name", {}).keys())
        missing_rate = sorted(audition_req - rated)
        assert not missing_rate, (
            f"{len(missing_rate)} audition-required school(s) in "
            f"school_eligibility.json have no curated base rate in "
            f"audition_base_rates.by_name — Φ5 wiring would route "
            f"these to the global default 0.25 silently:\n"
            + "\n".join(f"  {n!r}" for n in missing_rate)
        )
