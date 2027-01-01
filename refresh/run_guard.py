"""Pure run-guard decision: may a refresh run start now? No I/O."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class GuardDecision:
    allowed: bool
    last_started_at: datetime | None
    next_allowed_at: datetime | None


def _require_aware(value: datetime, name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware.")


def evaluate_guard(
    last_started_at: datetime | None, now: datetime, min_interval: timedelta
) -> GuardDecision:
    """Allow a run when there is no counted last run, the interval is zero, or it has elapsed.

    The boundary is inclusive: a run exactly ``min_interval`` after the last one is allowed.
    """
    _require_aware(now, "now")
    if last_started_at is None:
        return GuardDecision(allowed=True, last_started_at=None, next_allowed_at=None)
    _require_aware(last_started_at, "last_started_at")
    next_allowed_at = last_started_at + min_interval
    allowed = min_interval == timedelta(0) or now >= next_allowed_at
    return GuardDecision(
        allowed=allowed, last_started_at=last_started_at, next_allowed_at=next_allowed_at
    )
