"""Cross-data audit: every magnet whose curation calls out an audition
must have a matching by_cds eligibility entry that sets requires_audition.

Why: pre-fix the magnet_padmit.json notes for SDSCPA + CPMA said
"audition-required (filtered by J.3)", but their pubschls names
("San Diego SCPA" / "Creative Performing and Media Arts") didn't match
the eligibility by_name keys ("San Diego School of Creative and
Performing Arts" / "Creative and Performing Arts"). The audition
discount never applied — users with audition_skill_discount<1.0
silently got full p_admit on the magnets.

These tests pin the curation invariant: any magnet whose `notes`
mention "audition" must have a by_cds eligibility entry with
`requires_audition: true`. A by_name entry is insufficient because
the magnet's pubschls name often diverges from the program's
canonical name.

If a new audition-required magnet is added to magnet_padmit.json
without a matching eligibility by_cds row, this test fails — so the
curation error surfaces at test time rather than silently in
production.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

MAGNET_PATH = Path(".school_data_cache/magnet_padmit.json")
ELIGIBILITY_PATH = Path(".school_data_cache/school_eligibility.json")


@pytest.fixture(scope="module")
def magnet():
    if not MAGNET_PATH.exists():
        pytest.skip(f"{MAGNET_PATH} missing — curation file not on disk")
    return json.loads(MAGNET_PATH.read_text())


@pytest.fixture(scope="module")
def eligibility():
    if not ELIGIBILITY_PATH.exists():
        pytest.skip(f"{ELIGIBILITY_PATH} missing — curation file not on disk")
    return json.loads(ELIGIBILITY_PATH.read_text())


def _audition_magnets(magnet: dict) -> list[tuple[str, str, str]]:
    """Return (cds, school_name, notes) for magnets whose notes mention audition."""
    out: list[tuple[str, str, str]] = []
    for cds, entry in magnet.get("by_cds", {}).items():
        notes = (entry.get("notes") or "").lower()
        if "audition" in notes:
            out.append((cds, entry.get("school_name", ""), notes))
    return out


def test_audition_magnets_have_cds_eligibility_entry(magnet, eligibility):
    """Every magnet that claims audition-required has a CDS-keyed entry."""
    by_cds = eligibility.get("by_cds", {})
    missing: list[tuple[str, str]] = []
    for cds, name, _notes in _audition_magnets(magnet):
        if cds not in by_cds:
            missing.append((cds, name))
    assert not missing, (
        "Magnet entries claim 'audition-required' in their notes but have "
        "no CDS-keyed eligibility entry — the audition discount won't fire "
        "in apply_eligibility. Add a by_cds entry to "
        f"{ELIGIBILITY_PATH} with requires_audition=true for:\n"
        + "\n".join(f"  {cds}  {name}" for cds, name in missing)
    )


def test_audition_magnets_have_audition_flag_set(magnet, eligibility):
    """The CDS-keyed eligibility entry actually sets requires_audition=true."""
    by_cds = eligibility.get("by_cds", {})
    wrong_flag: list[tuple[str, str]] = []
    for cds, name, _notes in _audition_magnets(magnet):
        entry = by_cds.get(cds)
        if entry is None:
            continue  # caught by previous test
        if not entry.get("requires_audition"):
            wrong_flag.append((cds, name))
    assert not wrong_flag, (
        "Magnet+eligibility curation disagree about audition requirement. "
        "These CDS have requires_audition=false in eligibility but their "
        "magnet entry claims audition-required:\n"
        + "\n".join(f"  {cds}  {name}" for cds, name in wrong_flag)
    )


def test_audition_eligibility_entry_name_matches_pubschls(magnet, eligibility):
    """The eligibility entry's school_name matches pubschls — so the
    by_name fallback also works as a defense-in-depth path."""
    pytest.importorskip("src.scoring.schools.pubschls_loader")
    from src.scoring.schools.pubschls_loader import load_pubschls

    try:
        pubschls = load_pubschls()
    except FileNotFoundError:
        pytest.skip("pubschls not on disk")

    by_cds = eligibility.get("by_cds", {})
    mismatched: list[tuple[str, str, str]] = []
    for cds, magnet_name, _notes in _audition_magnets(magnet):
        elig = by_cds.get(cds)
        if elig is None:
            continue
        elig_name = elig.get("school_name", "")
        pubschls_entry = pubschls.get(cds)
        if pubschls_entry is None:
            continue
        pubschls_name = pubschls_entry.get("school_name", "")
        if elig_name != pubschls_name:
            mismatched.append((cds, elig_name, pubschls_name))
    assert not mismatched, (
        "Eligibility by_cds school_name doesn't match pubschls — the "
        "CDS lookup will still work, but the by_name fallback won't "
        "resolve. Update school_name in school_eligibility.json:\n"
        + "\n".join(
            f"  {cds}  elig={elig_n!r}  pubschls={pub_n!r}"
            for cds, elig_n, pub_n in mismatched
        )
    )
