"""The provenance gate (FR-007): decides which classified findings the workflow trusts.

Findings are accepted as returned or rejected with a reason, one at a time, and never
coerced. Reasons name rules and fields; the only model-supplied text in them is the
sanitized service name.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import JsonValue, ValidationError

from refresh.findings import Finding, PageText, RawClassification
from refresh.sources import SourceListError, normalize_url
from refresh.summary import RejectedFinding, safe_terminal_text

PROVENANCE_FIELDS = ("source_url", "quote", "confidence", "verification_state")
# A single word such as "Azure" is on every page; the shortest curated quote has 25 characters.
MIN_QUOTE_CHARS = 15
_MAX_SERVICE_CHARS = 80


@dataclass(frozen=True)
class ValidationResult:
    accepted: tuple[Finding, ...]
    rejected: tuple[RejectedFinding, ...]


def normalize_text(value: str) -> str:
    """NFKC-normalize and collapse every whitespace run to one space. Case is kept."""
    return " ".join(unicodedata.normalize("NFKC", value).split())


def quote_appears(quote: str, page_text: str) -> bool:
    """True when the quote is a contiguous passage of the page, ignoring whitespace layout."""
    normalized = normalize_text(quote)
    return bool(normalized) and normalized in normalize_text(page_text)


def _is_absent(value: JsonValue) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _field_problems(item: Mapping[str, JsonValue], error: ValidationError) -> str:
    """Describe a model validation failure by field name, never by value.

    The ``loc`` of an unknown key is the key itself, which the model controls, so it is
    reported as a fixed text.
    """
    locations = {str(detail["loc"][0]) for detail in error.errors() if detail["loc"]}
    known = [name for name in Finding.model_fields if name in locations]
    missing = [name for name in known if name in PROVENANCE_FIELDS and _is_absent(item.get(name))]
    invalid = [name for name in known if name not in missing]
    problems: list[str] = []
    if missing:
        problems.append(f"missing {', '.join(missing)}")
    if invalid:
        problems.append(f"invalid {', '.join(invalid)}")
    if locations - set(known):
        problems.append("unexpected field")
    return "; ".join(problems)


def _matches_page(source_url: str, page: PageText) -> bool:
    try:
        return normalize_url(source_url) == page.url
    except SourceListError:
        return False


def _provenance_problem(finding: Finding, page: PageText) -> str | None:
    """Return why a well-formed finding cannot be trusted, or None."""
    if not _matches_page(finding.source_url, page):
        return "source_url does not match the fetched page"
    if finding.verification_state != "verified":
        return "not verified by the classifier"
    if len(normalize_text(finding.quote)) < MIN_QUOTE_CHARS:
        return "quote too short to be evidence"
    if not quote_appears(finding.quote, page.text):
        return "quote not found on the fetched page"
    return None


def validate_findings(raw: RawClassification, page: PageText) -> ValidationResult:
    """Accept or reject each finding; the first failing rule gives the reason."""
    accepted: list[Finding] = []
    rejected: list[RejectedFinding] = []
    seen: dict[tuple[str, str | None, str], int] = {}

    for number, item in enumerate(raw.findings, start=1):
        try:
            finding = Finding.model_validate(item)
        except ValidationError as error:
            reason = f"finding {number}: {_field_problems(item, error)}"
            rejected.append(RejectedFinding(reason=reason, source_url=page.url))
            continue

        key = (finding.service, finding.feature, normalize_text(finding.quote))
        problem = _provenance_problem(finding, page)
        if problem is None and key in seen:
            problem = f"duplicate of finding {seen[key]}"
        if problem is not None:
            service = safe_terminal_text(finding.service)[:_MAX_SERVICE_CHARS]
            reason = f"finding {number} ({service}): {problem}"
            rejected.append(RejectedFinding(reason=reason, source_url=page.url))
            continue

        seen[key] = number
        accepted.append(finding)

    return ValidationResult(accepted=tuple(accepted), rejected=tuple(rejected))
