"""Run summary (FR-009): stored in refresh_runs.summary_json and shown to the operator."""

from __future__ import annotations

from pydantic import BaseModel, Field


class RejectedFinding(BaseModel):
    reason: str
    source_url: str | None = None


class RunSummary(BaseModel):
    added: int = Field(default=0, ge=0)
    changed: int = Field(default=0, ge=0)
    unchanged: int = Field(default=0, ge=0)
    deleted: int = Field(default=0, ge=0)
    rejected: list[RejectedFinding] = Field(default_factory=list)

    @classmethod
    def empty(cls) -> RunSummary:
        return cls()


def render_summary(summary: RunSummary) -> str:
    """Return the operator-facing run summary text."""
    lines = [
        "Run summary:",
        f"  added:     {summary.added}",
        f"  changed:   {summary.changed}",
        f"  unchanged: {summary.unchanged}",
        f"  deleted:   {summary.deleted}",
        f"  rejected:  {len(summary.rejected)}",
    ]
    for finding in summary.rejected:
        where = f" ({finding.source_url})" if finding.source_url else ""
        lines.append(f"    - {finding.reason}{where}")
    return "\n".join(lines)
