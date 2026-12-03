"""Auto-enumerate the SD-county charter inventory from pubschls.

Φ3 / workstream C.1: assigns each charter a TIER (T2 vs T4) by
inspecting the verified `DOC` (District of Charter authorization)
field from pubschls.txt. This is what auto-discovers every charter
in the county — previously the inventory was implicitly bounded by
whatever names appeared in `access_set.py::_COUNTYWIDE_CHARTER_PADMIT`,
which under-counted. (The p_admit values for T4 charters still come
from that hand-curated dict today; Φ5 / C.2's `charter_padmit.json`
replaces those values with per-CDS calibrated odds.)

Classification (per §C.1):

    T4 — countywide / address-independent lottery
         DOC ∈ {00, 02, 03}
           00 = County Office of Education (SDCOE-authorized)
           02 = State Board of Education
           03 = Statewide Benefit Charter

    T2 — in-district charter (district-authorized + operating
         in the authorizing district)
         DOC ∈ {52, 54, 56}
           52 = Elementary School District
           54 = Unified School District
           56 = High School District

    Edge case: DOC ∈ {52, 54, 56} but the operating district differs
         from the authorizing district. Rare — treat as T4 (the
         address-independence test holds because the school accepts
         students from outside its operating district's geographic
         boundary). Logged for manual review when an operating-
         district signal is available; without one we conservatively
         classify as T2 since the authorizer field is the only
         district hint pubschls carries.

Multi-campus charter handling: HTH, Classical Academy, Altus, and
HTH Learning operate 2+ campuses each with distinct CDS codes. We
classify per-CDS rather than per-org so each campus carries its own
admit-odds entry downstream (C.2 calibration).

Non-comprehensive school filter: continuation / alternative / special-
education / independent-study / community-day charters never feed the
access set. Delegates to `pubschls_loader.is_comprehensive` (the
canonical filter shared across access_set + district_inference + this
module) so the substring set is enforced consistently.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from src.scoring.schools.pubschls_loader import is_comprehensive

logger = logging.getLogger(__name__)

CharterTier = Literal["T4", "T2"]

# DOC code → tier mapping. The numeric codes are stored as strings in
# pubschls (zero-padded for ≤2 digits) so we match on string equality.
_T4_DOC_CODES = frozenset({"00", "02", "03"})
_T2_DOC_CODES = frozenset({"52", "54", "56"})

# Per-CDS T4 overrides — the "edge case" called out in the module
# docstring (DOC ∈ {52,54,56} but the lottery is countywide). Without
# an operating-district resolver we can't auto-detect this; the
# operator confirms via the focus-list (where these are tagged T4).
# Adding a charter here forces classify_charter → "T4" even when the
# DOC code says district-authorized.
#
# Confirmed entries:
#   - High Tech High org (HTH Learning) — single countywide lottery
#     across all 7 of its SDUSD-authorized (doc=54) campuses (High
#     Tech Middle / High / Middle Media Arts / High Media Arts /
#     Elementary / High (Liberty Station) / Elementary Explorer).
#     The 9 SDCOE-authorized (doc=00) HTH campuses don't need an
#     override — doc=00 already routes to T4 via the DOC table.
#   - Preuss School UCSD — operated by UCSD on the UCSD campus,
#     accepts low-income/first-gen students from across the county.
#     SDUSD-authorized but address-independent.
#   - Classical Academy (org) — both campuses run a single countywide
#     lottery despite being Springfield-Union-authorized.
_T4_OVERRIDE_CDS = frozenset({
    # HTH Learning / SDUSD-authorized (doc=54) — Liberty Station etc.
    "37683380101204",  # High Tech Middle
    "37683380106732",  # High Tech High International
    "37683380107573",  # High Tech Middle Media Arts
    "37683380108787",  # High Tech High Media Arts
    "37683380131565",  # High Tech Elementary
    "37683383731247",  # High Tech High (Liberty Station, original)
    "37683386117683",  # High Tech Elementary Explorer
    # Preuss School UCSD
    "37683383731189",
    # Classical Academy (Springfield-authorized, doc=52/56)
    "37680986116776",  # Classical Academy (K-8)
    "37681060111195",  # Classical Academy High
})


def classify_charter(school: dict) -> CharterTier | None:
    """Classify one pubschls-loaded school as T4 / T2 / not-a-charter.

    Args:
        school: dict from `pubschls_loader.load_pubschls()` (must carry
            the C.0 fields: `charter`, `doc`, `soc_type`).

    Returns:
        "T4" — countywide / address-independent lottery
        "T2" — district-authorized in-district lottery
        None — not a charter, or non-comprehensive school
    """
    if not school.get("charter"):
        return None
    if not is_comprehensive(school):
        return None
    cds = (school.get("cds") or "").strip()
    if cds in _T4_OVERRIDE_CDS:
        return "T4"
    doc = (school.get("doc") or "").strip()
    if doc in _T4_DOC_CODES:
        return "T4"
    if doc in _T2_DOC_CODES:
        return "T2"
    # Unknown DOC code — log for triage, treat as None to be safe.
    logger.warning(
        "Charter %s (CDS %s) has unrecognized DOC=%r; excluded from inventory",
        school.get("school_name"), school.get("cds"), doc,
    )
    return None


def build_charter_inventory(
    pubschls: dict[str, dict],
) -> dict[str, dict]:
    """Build the per-CDS charter inventory from a loaded pubschls dict.

    The inventory carries one entry per CDS-coded campus (multi-campus
    organizations like HTH appear N times, not once) with classification
    + the identity fields the access set needs.

    Returns:
        `{cds: {school_name, district_name, doc, doc_type, level,
                charter_tier, lat, lon}}` for every comprehensive
        charter in the loaded pubschls.
    """
    inventory: dict[str, dict] = {}
    for cds, s in pubschls.items():
        tier = classify_charter(s)
        if tier is None:
            continue
        inventory[cds] = {
            "cds": cds,
            "school_name": s.get("school_name"),
            "district_name": s.get("district_name"),
            "doc": s.get("doc"),
            "doc_type": s.get("doc_type"),
            "level": s.get("level"),
            "lat": s.get("lat"),
            "lon": s.get("lon"),
            "charter_tier": tier,
        }
    return inventory


def log_edge_cases(
    inventory: dict[str, dict],
    *,
    operating_district_resolver=None,
    log_dir: Path = Path("validation"),
) -> list[dict]:
    """Detect DOC ∈ {52,54,56} entries whose operating district differs
    from the authorizing district.

    `operating_district_resolver` is a callable (lat, lon) -> str | None
    that returns the district name covering the school's coordinates.
    Without a resolver, no edge cases are detected (the function is a
    no-op). When a resolver is provided, mismatches are logged to
    `{log_dir}/{date}_charter_edge_cases.json`.

    Returns the list of edge-case dicts written (empty when resolver is
    None or no mismatches found).
    """
    if operating_district_resolver is None:
        return []
    edges: list[dict] = []
    for entry in inventory.values():
        if entry["doc"] not in _T2_DOC_CODES:
            continue
        lat, lon = entry.get("lat"), entry.get("lon")
        if lat is None or lon is None:
            continue
        operating = operating_district_resolver(lat, lon)
        if operating is None:
            continue
        if operating != entry["district_name"]:
            edges.append({
                "cds": entry["cds"],
                "school_name": entry["school_name"],
                "authorizing_district": entry["district_name"],
                "operating_district": operating,
                "doc": entry["doc"],
            })
    if edges:
        log_dir.mkdir(parents=True, exist_ok=True)
        path = log_dir / f"{datetime.now(timezone.utc).date().isoformat()}_charter_edge_cases.json"
        path.write_text(json.dumps(edges, indent=2))
    return edges
