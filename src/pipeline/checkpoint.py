"""Pipeline checkpoint management."""

import json
import logging
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

CHECKPOINT_FILE = Path("data/pipeline_checkpoint.json")

# Ordered list of pipeline phases
PHASES = [
    "scrape",
    # sold_comps runs only when user_config.include_sold_comps is True.
    # Scrapes recently-sold listings into the DB BEFORE Claude analysis so
    # they get the same image-mode analysis + scoring as primary listings.
    # The Sales-tab write itself happens later in update_sheet.
    "sold_comps",
    "fetch_details",
    "unit_import",
    "enrich",
    "demographics",
    "download_images",
    # Preview write: render the sheet with everything we know so far
    # (price/sqft/schools/demographics/quiet) BEFORE the slow Claude pass.
    # Decouples raw data from Claude — the user can browse the dataset for
    # market research within minutes instead of waiting for the full run.
    # The later `update_sheet` overwrites these rows with full scores
    # once Claude completes.
    "update_sheet_preview",
    "claude_analysis",
    "extract_utilities",
    "update_sheet",
    "verify_freshness",
    "send_email",
]

# Named subsets for --phases CLI
PHASE_PRESETS = {
    "no-claude": [p for p in PHASES if p not in {"claude_analysis", "extract_utilities"}],
    "claude-only": ["claude_analysis", "extract_utilities", "update_sheet"],
    # `data-only` now includes the preview write so the sheet is usable
    # immediately after raw data is collected. Use `--phases data-only`
    # for a "give me the dataset, skip Claude" run.
    "data-only": ["scrape", "sold_comps", "fetch_details", "unit_import", "enrich", "demographics", "download_images", "update_sheet_preview"],
    "output-only": ["update_sheet", "verify_freshness", "send_email"],
    "all": list(PHASES),
    # Sold-only mode (--scrape-sold-only): scrape sold + write to Sales tab.
    # No Claude analysis or scoring in this preset — those happen in the
    # full pipeline (where sold flows through claude_analysis like primary).
    "sold-only": ["scrape", "fetch_details", "update_sheet"],
}


def load_checkpoint() -> dict:
    """Load checkpoint state from file."""
    if not CHECKPOINT_FILE.exists():
        return {"completed_phases": [], "run_id": None, "started_at": None}

    try:
        with open(CHECKPOINT_FILE) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"completed_phases": [], "run_id": None, "started_at": None}


def save_checkpoint(state: dict):
    """Save checkpoint state to file."""
    CHECKPOINT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CHECKPOINT_FILE, "w") as f:
        json.dump(state, f, indent=2, default=str)


def start_run() -> str:
    """Start a new pipeline run, return run_id."""
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    state = {
        "run_id": run_id,
        "started_at": datetime.now().isoformat(),
        "completed_phases": [],
        "phase_stats": {},
    }
    save_checkpoint(state)
    logger.info(f"Started pipeline run: {run_id}")
    return run_id


def mark_phase_complete(phase: str, stats: dict | None = None):
    """Mark a phase as complete."""
    state = load_checkpoint()
    if phase not in state["completed_phases"]:
        state["completed_phases"].append(phase)
    if stats:
        state.setdefault("phase_stats", {})[phase] = stats
    state["last_completed"] = phase
    state["last_completed_at"] = datetime.now().isoformat()
    save_checkpoint(state)
    logger.info(f"Checkpoint: {phase} complete")


def get_resume_phase(from_phase: str | None = None) -> str | None:
    """Get the phase to resume from.

    Args:
        from_phase: If specified, start from this phase (ignoring checkpoint)

    Returns:
        Phase name to start from, or None to start fresh
    """
    if from_phase:
        if from_phase not in PHASES:
            raise ValueError(f"Unknown phase: {from_phase}. Valid: {PHASES}")
        return from_phase

    state = load_checkpoint()
    completed = state.get("completed_phases", [])

    if not completed:
        return None  # Start fresh

    # Find next incomplete phase
    for phase in PHASES:
        if phase not in completed:
            return phase

    return None  # All complete, start fresh


def clear_checkpoint():
    """Clear checkpoint for fresh run."""
    if CHECKPOINT_FILE.exists():
        CHECKPOINT_FILE.unlink()
    logger.info("Checkpoint cleared")


def get_status() -> str:
    """Get human-readable checkpoint status."""
    state = load_checkpoint()
    if not state.get("run_id"):
        return "No active run"

    completed = state.get("completed_phases", [])
    remaining = [p for p in PHASES if p not in completed]

    return (
        f"Run: {state['run_id']}\n"
        f"Started: {state.get('started_at', 'unknown')}\n"
        f"Completed: {', '.join(completed) or 'none'}\n"
        f"Remaining: {', '.join(remaining) or 'none'}"
    )
