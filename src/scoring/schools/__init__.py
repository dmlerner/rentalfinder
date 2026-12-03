"""School scoring v4.1 — boundary-based assignment + access tiers + floor/ceiling.

Current spec: docs/plans/2026-05-17-school-scoring-complete-sd-coverage.md
Foundational design (archived): docs/archive/2026-05-11-school-scoring-thorough-design.md

This package replaces the closest-school heuristic in
`src/scoring/school_scorer.py` with a real attendance-boundary model
and exposes per-house floor + envelope school scores, plus the §J
top-HS access fidelity layer (overlay-conflict resolution, eligibility
filtering, per-tier reachability flags) and the §K data-freshness
operational layer (calibration staleness audit + annual refresh
runbook).
"""
