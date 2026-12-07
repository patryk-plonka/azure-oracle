"""Database run lifecycle. Touches only the refresh_runs table."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from refresh.models import RefreshRun, RunStatus
from refresh.run_guard import GuardDecision, evaluate_guard
from refresh.settings import RunSettings
from refresh.summary import RunSummary

# Constant key for pg_advisory_xact_lock; only refresh runs take it.
RUN_GUARD_LOCK_KEY = 0x0A21_7EF5
ABANDONED_RUN_ERROR = "AbandonedRun"
COUNTED_STATUSES = (RunStatus.RUNNING.value, RunStatus.SUCCEEDED.value)


@dataclass(frozen=True)
class RunStart:
    run_id: UUID
    decision: GuardDecision
    abandoned_run_ids: tuple[UUID, ...]


def begin_run(session: Session, settings: RunSettings, now: datetime) -> RunStart:
    """Atomically expire abandoned runs, evaluate the guard, and record the start or skip."""
    with session.begin():
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": RUN_GUARD_LOCK_KEY})
        abandoned = session.scalars(
            update(RefreshRun)
            .where(
                RefreshRun.status == RunStatus.RUNNING.value,
                RefreshRun.started_at < now - settings.stale_run_after,
            )
            .values(status=RunStatus.FAILED.value, finished_at=now, error_type=ABANDONED_RUN_ERROR)
            .returning(RefreshRun.id)
            .execution_options(synchronize_session=False)
        ).all()
        last_started_at = session.scalar(
            select(func.max(RefreshRun.started_at)).where(RefreshRun.status.in_(COUNTED_STATUSES))
        )
        decision = evaluate_guard(last_started_at, now, settings.min_interval)
        run = RefreshRun(
            id=uuid4(),
            started_at=now,
            finished_at=None if decision.allowed else now,
            status=(RunStatus.RUNNING if decision.allowed else RunStatus.SKIPPED).value,
            llm_backend=settings.llm_backend.value,
            min_interval_seconds=int(settings.min_interval.total_seconds()),
        )
        session.add(run)
    return RunStart(run_id=run.id, decision=decision, abandoned_run_ids=tuple(abandoned))


def finish_run(session: Session, run_id: UUID, summary: RunSummary, now: datetime) -> None:
    """Mark a run succeeded, whatever its current status (overwrites an AbandonedRun marker)."""
    with session.begin():
        session.execute(
            update(RefreshRun)
            .where(RefreshRun.id == run_id)
            .values(
                status=RunStatus.SUCCEEDED.value,
                finished_at=now,
                summary_json=summary.model_dump_json(),
                error_type=None,
            )
            .execution_options(synchronize_session=False)
        )


def fail_run(session: Session, run_id: UUID, error: BaseException, now: datetime) -> None:
    """Mark a run failed, storing only the exception class name (never its message)."""
    with session.begin():
        session.execute(
            update(RefreshRun)
            .where(RefreshRun.id == run_id)
            .values(
                status=RunStatus.FAILED.value,
                finished_at=now,
                error_type=type(error).__name__[:128],
            )
            .execution_options(synchronize_session=False)
        )
