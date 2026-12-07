"""Operator command line for the refresh workflow: ``uv run python -m refresh``.

Never echoes database configuration or exception messages: failures are reported by
exception class name only (cf. ``onboarding_cli.OnboardingCliError``).
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from database import DatabaseConfigurationError, create_session_factory
from refresh.settings import (
    MIN_INTERVAL_ENV,
    STALE_RUN_AFTER,
    LlmBackend,
    RefreshConfigError,
    RunSettings,
    resolve_min_interval,
)
from refresh.summary import render_summary
from refresh.workflow import RunOutcome, run_refresh

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

SessionFactoryBuilder = Callable[[], Callable[[], Session]]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m refresh",
        description="Refresh AzLimits limitation data from the source list (operator-run).",
    )
    parser.add_argument(
        "--llm-backend",
        choices=[backend.value for backend in LlmBackend],
        default=LlmBackend.CLAUDE_CODE.value,
        help="LLM backend for extraction and classification (default: %(default)s).",
    )
    parser.add_argument(
        "--min-interval-hours",
        type=float,
        default=None,
        help=(
            f"Minimum hours between runs; overrides {MIN_INTERVAL_ENV} (default 24). "
            "0 disables the guard."
        ),
    )
    return parser


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value is not None else "unknown"


def _stale_hours() -> str:
    return f"{STALE_RUN_AFTER.total_seconds() / 3600:g}h"


def render_outcome(outcome: RunOutcome, backend: LlmBackend) -> tuple[list[str], list[str]]:
    """Return (stdout lines, stderr lines) for a run outcome."""
    out: list[str] = []
    err: list[str] = []
    if outcome.abandoned_run_ids:
        out.append(
            f"Marked {len(outcome.abandoned_run_ids)} abandoned run(s) as failed "
            f"(running longer than {_stale_hours()})."
        )
    if outcome.kind == "completed":
        out.append(f"Refresh run {outcome.run_id} completed (backend: {backend.value}).")
        if outcome.summary is not None:
            out.append(render_summary(outcome.summary))
    elif outcome.kind == "skipped":
        out.append(
            f"Skipped: last run started at {_iso(outcome.decision.last_started_at)}; "
            f"next run allowed at {_iso(outcome.decision.next_allowed_at)}."
        )
    else:
        err.append(f"Refresh run failed ({outcome.error_type}).")
    return out, err


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    session_factory_builder: SessionFactoryBuilder = create_session_factory,
) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_request:
        # argparse exits 2 on usage errors and 0 for --help.
        return exit_request.code if isinstance(exit_request.code, int) else EXIT_USAGE

    try:
        min_interval = resolve_min_interval(
            args.min_interval_hours, os.environ if env is None else env
        )
    except RefreshConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return EXIT_USAGE

    backend = LlmBackend(args.llm_backend)
    settings = RunSettings(llm_backend=backend, min_interval=min_interval)

    try:
        outcome = run_refresh(session_factory_builder(), settings)
    except (DatabaseConfigurationError, SQLAlchemyError) as error:
        print(f"Database unavailable ({type(error).__name__}).", file=sys.stderr)
        return EXIT_FAILED

    out, err = render_outcome(outcome, backend)
    for line in out:
        print(line)
    for line in err:
        print(line, file=sys.stderr)
    return EXIT_FAILED if outcome.kind == "failed" else EXIT_OK
