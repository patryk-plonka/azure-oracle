"""Shared fakes for the refresh classification tests: no LLM, no network."""

from typing import Any

from refresh.findings import PageText

PAGE_URL = "https://learn.microsoft.com/en-us/troubleshoot/azure/firewall/firewall-known-issues"
QUOTE = "Availability zones can only be configured during deployment."
PAGE = PageText(
    url=PAGE_URL,
    title="Azure Firewall known issues and limitations",
    source_type="learn_troubleshoot",
    text=f"Known issues\nIssue | Description | Mitigation\nZones | {QUOTE} | Redeploy.\n",
)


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
