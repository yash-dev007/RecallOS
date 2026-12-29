"""Deterministic SM-2 scheduler (spec §9). Independent of any AI provider."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


def quality_from_score(score: float) -> int:
    """Map a 0–100 evaluation score to SM-2 quality 0–5."""
    score = max(0.0, min(100.0, score))
    if score >= 90:
        return 5
    if score >= 75:
        return 4
    if score >= 60:
        return 3
    if score >= 40:
        return 2
    if score >= 20:
        return 1
    return 0


@dataclass(frozen=True)
class MemoryState:
    repetitions: int = 0
    ease_factor: float = 2.5
    interval_days: float = 0.0
    lapses: int = 0


@dataclass(frozen=True)
class ReviewResult:
    quality: int
    repetitions: int
    ease_factor: float
    interval_days: float
    lapses: int
    next_review_at: datetime


def review(state: MemoryState, score: float, now: datetime | None = None) -> ReviewResult:
    """Advance SM-2 state for one review. Pure function — easy to test."""
    now = now or datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    quality = quality_from_score(score)

    ease = state.ease_factor + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    ease = max(1.3, ease)

    if quality < 3:
        repetitions = 0
        # A lapse must resurface much sooner than a first success (also 1 day
        # below): 10 minutes, so failed items return the same study session.
        interval = 10 / (24 * 60)
        lapses = state.lapses + 1
    else:
        repetitions = state.repetitions + 1
        lapses = state.lapses
        if repetitions == 1:
            interval = 1.0
        elif repetitions == 2:
            interval = 6.0
        else:
            interval = round(state.interval_days * ease)

    return ReviewResult(
        quality=quality,
        repetitions=repetitions,
        ease_factor=round(ease, 4),
        interval_days=float(interval),
        lapses=lapses,
        next_review_at=now + timedelta(days=float(interval)),
    )


def initial_state() -> MemoryState:
    return MemoryState()
