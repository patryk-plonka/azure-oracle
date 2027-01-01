"""Run summary (FR-009): stored in refresh_runs.summary_json and shown to the operator."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from refresh.findings import Finding

# Same pattern as onboarding_cli (which this package may not import), plus the C1 controls.
_TERMINAL_CONTROL_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))"
    r"|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x84\x86-\x9f]"
)
_MAX_QUOTE_CHARS = 100


class RejectedFinding(BaseModel):
    reason: str
    source_url: str | None = None


class RunSummary(BaseModel):
    added: int = Field(default=0, ge=0)
    changed: int = Field(default=0, ge=0)
    unchanged: int = Field(default=0, ge=0)
    deleted: int = Field(default=0, ge=0)
    rejected: list[RejectedFinding] = Field(default_factory=list)
    # The pages this run fetched, and the findings it accepted but did not apply.
    sources: list[str] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)

    @classmethod
    def empty(cls) -> RunSummary:
        return cls()


def safe_terminal_text(value: str) -> str:
    """Return untrusted text as one printable line, without terminal control sequences."""
    return " ".join(_TERMINAL_CONTROL_RE.sub("", value).split())


def _render_finding(finding: Finding) -> str:
    quote = safe_terminal_text(finding.quote)
    if len(quote) > _MAX_QUOTE_CHARS:
        quote = f"{quote[:_MAX_QUOTE_CHARS]}…"
    return (
        f"    + {safe_terminal_text(finding.service)} | {finding.support_status} | "
        f'{finding.limitation_type} | {finding.confidence} | "{quote}"'
    )


def render_summary(summary: RunSummary) -> str:
    """Return the operator-facing run summary text."""
    lines = ["Run summary:"]
    lines.extend(f"  source:    {url}" for url in summary.sources)
    if summary.sources or summary.findings:
        lines.append(f"  accepted:  {len(summary.findings)} (not applied: classification preview)")
        lines.extend(_render_finding(finding) for finding in summary.findings)
    lines.extend(
        [
            f"  added:     {summary.added}",
            f"  changed:   {summary.changed}",
            f"  unchanged: {summary.unchanged}",
            f"  deleted:   {summary.deleted}",
            f"  rejected:  {len(summary.rejected)}",
        ]
    )
    for finding in summary.rejected:
        where = f" ({finding.source_url})" if finding.source_url else ""
        lines.append(f"    - {finding.reason}{where}")
    return "\n".join(lines)
