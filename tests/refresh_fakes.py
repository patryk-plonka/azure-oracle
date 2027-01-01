"""Shared fakes for the refresh classification tests: no LLM, no network."""

from dataclasses import dataclass, field
from typing import Any

from refresh.fetch import PageSource
from refresh.findings import PageText, RawClassification

PAGE_URL = "https://learn.microsoft.com/en-us/troubleshoot/azure/firewall/firewall-known-issues"
QUOTE = "Availability zones can only be configured during deployment."
PAGE = PageText(
    url=PAGE_URL,
    title="Azure Firewall known issues and limitations",
    source_type="learn_troubleshoot",
    text=f"Known issues\nIssue | Description | Mitigation\nZones | {QUOTE} | Redeploy.\n",
)
SOURCE = PageSource(url=PAGE.url, title=PAGE.title, source_type=PAGE.source_type)


def finding_payload(**overrides: Any) -> dict[str, Any]:
    """Return one raw finding that is valid for ``PAGE``, with the given fields replaced."""
    payload: dict[str, Any] = {
        "service": "Azure Firewall",
        "feature": "Availability zones",
        "support_status": "known_issue",
        "limitation_type": "behavior",
        "quote": QUOTE,
        "confidence": "high",
        "verification_state": "verified",
        "source_url": PAGE_URL,
    }
    return payload | overrides


@dataclass
class FakeClassifier:
    """Returns canned raw findings, or raises; records the pages it was given."""

    findings: list[dict[str, Any]] = field(default_factory=list)
    error: Exception | None = None
    pages: list[PageText] = field(default_factory=list)

    def classify(self, page: PageText) -> RawClassification:
        self.pages.append(page)
        if self.error is not None:
            raise self.error
        return RawClassification(findings=self.findings)


def mixed_findings() -> list[dict[str, Any]]:
    """Return two findings valid for ``PAGE`` and three that are rejected."""
    return [
        finding_payload(),
        finding_payload(quote=None),
        finding_payload(feature="Zone redundancy"),
        finding_payload(verification_state="needs_review"),
        finding_payload(quote="This sentence is not on the page."),
    ]


MIXED_REASONS = [
    "finding 2: missing quote",
    "finding 4 (Azure Firewall): not verified by the classifier",
    "finding 5 (Azure Firewall): quote not found on the fetched page",
]
