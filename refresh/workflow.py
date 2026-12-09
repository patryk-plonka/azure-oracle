"""Refresh run orchestration. S-03/S-04 plug fetch, classify and apply in as the body."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from refresh.run_guard import GuardDecision
from refresh.runs import begin_run, fail_run, finish_run
from refresh.settings import RunSettings
from refresh.summary import RunSummary


class RunBody(Protocol):
    def __call__(self, settings: RunSettings) -> RunSummary: ...


def empty_body(settings: RunSettings) -> RunSummary:
    """S-01 seam: the run does nothing yet."""
    return RunSummary.empty()


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class RunOutcome:
    kind: Literal["completed", "skipped", "failed"]
    run_id: UUID
    decision: GuardDecision
    summary: RunSummary | None = None
    error_type: str | None = None
    abandoned_run_ids: tuple[UUID, ...] = ()


def run_refresh(
    session_factory: Callable[[], Session],
    settings: RunSettings,
    body: RunBody = empty_body,
    clock: Callable[[], datetime] = utc_now,
) -> RunOutcome:
    """Guard, record and run one refresh. Body exceptions are recorded, not re-raised.

    ``KeyboardInterrupt``/``SystemExit`` during the body are recorded as failed and then
    re-raised, so an interrupted run never blocks the next one for the full interval.
    """
    with session_factory() as session:
        start = begin_run(session, settings, clock())

    if not start.decision.allowed:
        return RunOutcome(
            kind="skipped",
            run_id=start.run_id,
            decision=start.decision,
            abandoned_run_ids=start.abandoned_run_ids,
        )

    try:
        summary = body(settings)
    except BaseException as error:
        try:
            with session_factory() as session:
                fail_run(session, start.run_id, error, clock())
        except SQLAlchemyError:
            # Recording an interrupt is best-effort: never let a database error replace
            # the operator's Ctrl-C/exit. The row is reclaimed later as AbandonedRun.
            if isinstance(error, Exception):
                raise
        if not isinstance(error, Exception):
            raise
        return RunOutcome(
            kind="failed",
            run_id=start.run_id,
            decision=start.decision,
            error_type=type(error).__name__,
            abandoned_run_ids=start.abandoned_run_ids,
        )

    with session_factory() as session:
        finish_run(session, start.run_id, summary, clock())
    return RunOutcome(
        kind="completed",
        run_id=start.run_id,
        decision=start.decision,
        summary=summary,
        abandoned_run_ids=start.abandoned_run_ids,
    )
