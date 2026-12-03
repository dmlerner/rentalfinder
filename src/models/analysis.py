# src/models/analysis.py
"""Immutable analysis result models."""

from dataclasses import dataclass


@dataclass(frozen=True)
class DogAnalysis:
    """Result of dog suitability analysis."""

    score: int  # 1-100
    notes: str
    has_yard: bool = False
    yard_fenced: bool = False


@dataclass(frozen=True)
class ScamAnalysis:
    """Result of scam detection."""

    is_scam: bool
    reason: str | None = None
    confidence: float = 0.0


@dataclass(frozen=True)
class ListingAnalysis:
    """Complete analysis of a listing."""

    dog: DogAnalysis
    aesthetics: int  # 1-100
    value_score: int  # 1-100 (is price fair for what you see?)
    scam: ScamAnalysis
    analyzed_by: str = "claude"  # 'claude' or 'heuristic'
