"""What a classified finding is, and the backend-neutral ``Classifier`` interface.

The field values are copied from the deprecated ``seed.py`` (``SUPPORTED_VALUES``), which
this package may not import; ``tests/test_refresh_findings.py`` keeps the two in step.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal, Protocol, get_args

from pydantic import BaseModel, ConfigDict, JsonValue, StringConstraints

SupportStatus = Literal[
    "deprecated",
    "known_issue",
    "not_supported",
    "partially_supported",
    "preview",
    "retired",
    "support_ticket_required",
    "supported",
]
LimitationType = Literal[
    "auth_restriction",
    "behavior",
    "compatibility",
    "error_code",
    "feature_gap",
    "feature_removed",
    "gated",
    "lifecycle",
    "network_restriction",
    "operation_restriction",
    "platform_limitation",
    "platform_restriction",
    "preview_only",
    "quota_limit",
    "recommendation",
    "region_restriction",
    "sku_restriction",
    "tooling",
]
Confidence = Literal["high", "medium"]
VerificationState = Literal["verified", "needs_review"]

SUPPORT_STATUSES: frozenset[str] = frozenset(get_args(SupportStatus))
LIMITATION_TYPES: frozenset[str] = frozenset(get_args(LimitationType))
CONFIDENCES: frozenset[str] = frozenset(get_args(Confidence))
VERIFICATION_STATES: frozenset[str] = frozenset(get_args(VerificationState))

# The String(255) columns of ``limitations`` (models.py).
_COLUMN_CHARS = 255

_RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
_RequiredColumn = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=_COLUMN_CHARS)
]
_OptionalText = Annotated[str, StringConstraints(strip_whitespace=True)] | None
_OptionalColumn = (
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=_COLUMN_CHARS)] | None
)


@dataclass(frozen=True)
class PageText:
    """One fetched page: the exact text the classifier reads and the quote check uses."""

    url: str
    title: str
    source_type: str
    text: str


class Finding(BaseModel):
    """One Azure limitation stated on a source page, with its provenance."""

    # Strict: a wrong type is rejected, never coerced.
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    service: _RequiredColumn
    feature: _OptionalText = None
    support_status: SupportStatus
    limitation_type: LimitationType
    condition: _OptionalText = None
    details: _OptionalText = None
    environment: _OptionalColumn = None
    region: _OptionalColumn = None
    sku_tier: _OptionalColumn = None
    auth_mode: _OptionalColumn = None
    network_mode: _OptionalColumn = None
    workaround: _OptionalText = None
    quote: _RequiredText
    confidence: Confidence
    verification_state: VerificationState
    source_url: _RequiredText


class RawClassification(BaseModel):
    """Untrusted backend output: only known to be a list of objects."""

    findings: list[dict[str, JsonValue]]


class ClassifierError(Exception):
    """A backend could not classify the page; the run fails with the class name."""


class Classifier(Protocol):
    def classify(self, page: PageText) -> RawClassification: ...


def finding_json_schema() -> dict[str, JsonValue]:
    """Return the JSON schema of ``{"findings": [Finding, ...]}`` for schema-constrained output."""
    return {
        "type": "object",
        "properties": {"findings": {"type": "array", "items": Finding.model_json_schema()}},
        "required": ["findings"],
        "additionalProperties": False,
    }
