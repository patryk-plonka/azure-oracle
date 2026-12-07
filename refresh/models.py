"""Tables owned by the refresh workflow.

They live on their own declarative base so that ``refresh/`` never imports the
API's ``models.Base`` (AGENTS.md allows only ``Source`` and ``Limitation``).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class RefreshBase(DeclarativeBase):
    pass


class RunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class RefreshRun(RefreshBase):
    __tablename__ = "refresh_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'succeeded', 'failed', 'skipped')",
            name="ck_refresh_runs_status_allowed",
        ),
        CheckConstraint(
            "min_interval_seconds >= 0",
            name="ck_refresh_runs_min_interval_non_negative",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    llm_backend: Mapped[str] = mapped_column(String(32), nullable=False)
    min_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    summary_json: Mapped[str | None] = mapped_column(Text)
    # Exception class name only, never a message (messages may carry secrets).
    error_type: Mapped[str | None] = mapped_column(String(128))
