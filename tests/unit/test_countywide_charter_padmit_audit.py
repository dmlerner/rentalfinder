"""Audit: every _COUNTYWIDE_CHARTER_PADMIT entry must be a real T4 pubschls record.

Pre-Φ3 the dict was the name-based countywide-charter inventory.
Φ3 (commit 2710b8d) introduced DOC-based classification; post-Φ3
the dict is consulted ONLY when classify_charter(s) returns "T4"
(DOC ∈ {00, 02, 03}). Entries that don't match a real pubschls
record never fire; entries whose pubschls record classifies as
T2 (DOC ∈ {52, 54, 56}) also never fire because they take the
T2 branch instead.

Commit a142a1d pruned 10 dead entries that had accumulated over
time. These tests pin the invariant so the same drift can't recur.
"""
from __future__ import annotations

import pytest

from src.scoring.schools.access_set import _COUNTYWIDE_CHARTER_PADMIT
from src.scoring.schools.charter_classifier import classify_charter


@pytest.fixture(scope="module")
def pubschls():
    try:
        from src.scoring.schools.pubschls_loader import load_pubschls
        return load_pubschls()
    except FileNotFoundError:
        pytest.skip("pubschls not on disk")


def test_every_entry_matches_a_pubschls_record(pubschls):
    """Each dict key is the exact pubschls school_name of some school."""
    pubschls_names = {s.get("school_name") for s in pubschls.values()}
    unmatched = [k for k in _COUNTYWIDE_CHARTER_PADMIT if k not in pubschls_names]
    assert not unmatched, (
        "These _COUNTYWIDE_CHARTER_PADMIT entries don't match any "
        "pubschls record — the dict lookup will silently miss and "
        "fall back to _CHARTER_PADMIT_DEFAULT. Either fix the name "
        "to match pubschls or remove the entry:\n"
        + "\n".join(f"  {n!r}" for n in unmatched)
    )


def test_every_entry_classifies_as_t4(pubschls):
    """Each entry corresponds to a school the DOC-based classifier
    routes to T4. The dict is only consulted on the T4 branch; entries
    whose record is T2 (DOC ∈ {52,54,56}) or non-charter are dead.
    """
    not_t4: list[tuple[str, str]] = []
    for name in _COUNTYWIDE_CHARTER_PADMIT:
        for s in pubschls.values():
            if s.get("school_name") != name:
                continue
            tier = classify_charter(s)
            if tier != "T4":
                not_t4.append((name, tier or "non-charter"))
            break
    assert not not_t4, (
        "These _COUNTYWIDE_CHARTER_PADMIT entries match pubschls but "
        "don't classify as T4 — the dict is only consulted on the T4 "
        "branch, so these values never fire. Either fix the pubschls "
        "DOC field, add a per-CDS charter-classification override, or "
        "remove the entry:\n"
        + "\n".join(f"  {n!r} → classifies as {t}" for n, t in not_t4)
    )


def test_every_entry_has_valid_probability():
    """0.0 ≤ p_admit ≤ 1.0 — sanity check on hand-curated values."""
    bad = [(k, v) for k, v in _COUNTYWIDE_CHARTER_PADMIT.items()
           if not (0.0 <= v <= 1.0)]
    assert not bad, (
        f"_COUNTYWIDE_CHARTER_PADMIT entries with p_admit outside "
        f"[0, 1]: {bad}"
    )
