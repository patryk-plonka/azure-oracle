"""The provenance gate (FR-007): decides which classified findings the workflow trusts.

Findings are accepted as returned or rejected with a reason, one at a time, and never
coerced; only ``source_url`` is stored as the page's own URL once it matched. Reasons name
rules and fields; the only model-supplied text in them is the sanitized service name.
"""

from __future__ import annotations

import re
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
# The sources where anyone can write the text that is quoted.
_PUBLIC_COMMENT_TYPE = "github_repo_issue"

# Superscript digits are footnote references, written " [2]" as html_to_text does. NFKC alone
# would turn 800 with footnote 2 into 8002.
_SUPERSCRIPT_RE = re.compile("[\u00b9\u00b2\u00b3\u2070\u2074-\u2079]+")
# Invisible characters are dropped; typographic hyphens and quotation marks become plain ones.
_PLAIN_CHARACTERS = str.maketrans(
    dict.fromkeys("\u00ad\u200b\u200c\u200d\u2060\ufeff")
    | dict.fromkeys("\u2010\u2011", "-")
    | dict.fromkeys("\u2018\u2019", "'")
    | dict.fromkeys("\u201c\u201d", '"')
)
# NUL stands for the edge of a quote: a match means the edge is inside a word or a number.
_CUT_RE = re.compile(r"\w\x00\w|\d[.,]\x00\d|\d\x00[.,]\d")
_NEGATION_RE = re.compile(r"(?:\b(?:not|no|never|cannot|without)\s|n't\s|\bnon-)$", re.IGNORECASE)


@dataclass(frozen=True)
class ValidationResult:
    accepted: tuple[Finding, ...]
    rejected: tuple[RejectedFinding, ...]


def normalize_text(value: str) -> str:
    """Reduce text to what a reader sees: NFKC, plain punctuation, single spaces. Case is kept."""
    marked = _SUPERSCRIPT_RE.sub(r" [\g<0>]", value)
    return " ".join(unicodedata.normalize("NFKC", marked).translate(_PLAIN_CHARACTERS).split())


def _is_cut(left: str, right: str) -> bool:
    return _CUT_RE.search(f"{left[-2:]}\x00{right[:2]}") is not None


def quote_appears(quote: str, page_text: str) -> bool:
    """True when the quote is a contiguous passage of the page, ignoring whitespace layout.

    A passage that starts or ends inside a word or number, or right after a negation, does not
    count: "supported in Basic" is no evidence when the page says "unsupported in Basic".
    """
    passage, text = normalize_text(quote), normalize_text(page_text)
    if not passage:
        return False
    start = text.find(passage)
    while start != -1:
        end = start + len(passage)
        before = text[max(0, start - 10) : start]
        if not (
            _is_cut(before, passage)
            or _is_cut(passage, text[end : end + 2])
            or _NEGATION_RE.search(before)
        ):
            return True
        start = text.find(passage, start + 1)
    return False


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
    if page.source_type == _PUBLIC_COMMENT_TYPE and finding.confidence != "medium":
        return "confidence must be medium for a GitHub issue"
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
        accepted.append(finding.model_copy(update={"source_url": page.url}))

    return ValidationResult(accepted=tuple(accepted), rejected=tuple(rejected))
