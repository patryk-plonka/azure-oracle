"""Tables owned by the refresh workflow.

They live on their own declarative base so that ``refresh/`` never imports the
API's ``models.Base`` (AGENTS.md allows only ``Source`` and ``Limitation``).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Integer, String, Text, UniqueConstraint, func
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


class SourceOrigin(StrEnum):
    POC_REPORT = "poc_report"
    EXISTING_RECORD = "existing_record"
    OPERATOR = "operator"


SOURCE_TYPES: tuple[str, ...] = (
    "learn_docs",
    "learn_troubleshoot",
    "github_docs_repo",
    "github_repo_issue",
)


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class RefreshSource(RefreshBase):
    """One page on the crawl list. No FK to ``sources``: the list outlives deleted records."""

    __tablename__ = "refresh_sources"
    __table_args__ = (
        UniqueConstraint("url", name="uq_refresh_sources_url"),
        CheckConstraint("btrim(title) <> ''", name="ck_refresh_sources_title_not_blank"),
        CheckConstraint(
            f"source_type IN ({_sql_in(SOURCE_TYPES)})",
            name="ck_refresh_sources_source_type_allowed",
        ),
        CheckConstraint(
            f"origin IN ({_sql_in(tuple(origin.value for origin in SourceOrigin))})",
            name="ck_refresh_sources_origin_allowed",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    origin: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
