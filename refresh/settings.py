"""Resolved run configuration for the refresh workflow."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

MIN_INTERVAL_ENV = "REFRESH_MIN_INTERVAL_HOURS"
DEFAULT_MIN_INTERVAL = timedelta(hours=24)
# One year: keeps min_interval_seconds far inside the Integer column and timedelta range.
MAX_MIN_INTERVAL_HOURS = 8760.0
# A `running` row older than this is treated as abandoned (process killed uncatchably).
STALE_RUN_AFTER = timedelta(hours=6)


class LlmBackend(StrEnum):
    CLAUDE_CODE = "claude-code"


class RefreshConfigError(ValueError):
    """Invalid refresh configuration. Messages name the setting, never other env values."""


@dataclass(frozen=True)
class RunSettings:
    llm_backend: LlmBackend
    min_interval: timedelta
    stale_run_after: timedelta = STALE_RUN_AFTER


def _parse_hours(raw: str | float, setting: str) -> timedelta:
    try:
        hours = float(raw)
    except (TypeError, ValueError) as error:
        raise RefreshConfigError(f"{setting} must be a number of hours.") from error
    if not math.isfinite(hours):
        raise RefreshConfigError(f"{setting} must be a finite number of hours.")
    if hours < 0:
        raise RefreshConfigError(f"{setting} must not be negative.")
    if hours > MAX_MIN_INTERVAL_HOURS:
        raise RefreshConfigError(f"{setting} must be at most {MAX_MIN_INTERVAL_HOURS:g} hours.")
    return timedelta(hours=hours)


def resolve_min_interval(cli_hours: float | None, env: Mapping[str, str]) -> timedelta:
    """Return the minimum interval: CLI flag, then REFRESH_MIN_INTERVAL_HOURS, then 24h."""
    if cli_hours is not None:
        return _parse_hours(cli_hours, "--min-interval-hours")
    raw = env.get(MIN_INTERVAL_ENV)
    if raw is not None and raw.strip() != "":
        return _parse_hours(raw.strip(), MIN_INTERVAL_ENV)
    return DEFAULT_MIN_INTERVAL
