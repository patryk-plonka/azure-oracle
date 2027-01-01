"""Provenance gate: the quote check and every rejection rule. Needs no database."""

from dataclasses import replace
from typing import Any

import pytest

from refresh.findings import PageText, RawClassification
from refresh.validation import (
    MIN_QUOTE_CHARS,
    ValidationResult,
    normalize_text,
    quote_appears,
    validate_findings,
)
from tests.refresh_fakes import PAGE, PAGE_URL, QUOTE, finding_payload

SENTINEL = "SENTINEL-do-not-echo"


def _validate(*items: dict[str, Any], page: PageText = PAGE) -> ValidationResult:
    return validate_findings(RawClassification(findings=list(items)), page)


def _reason(item: dict[str, Any], page: PageText = PAGE) -> str:
    result = _validate(item, page=page)
    assert result.accepted == ()
    [rejected] = result.rejected
    assert rejected.source_url == page.url
    return rejected.reason


# ------- Quote check -------


def test_normalize_text_collapses_whitespace_and_keeps_case() -> None:
    assert normalize_text("  Basic\u00a0SKU \n\t is ﬁne ") == "Basic SKU is fine"


@pytest.mark.parametrize(
    ("quote", "page_text", "expected"),
    [
        ("Not supported in Basic.", "Note: Not supported in Basic. See docs.", True),
        ("Not  supported\nin Basic.", "Not supported in\n  Basic.", True),
        ("Not supported in Basic.", "Not supported in\u00a0Basic.", True),
        ("not supported in basic.", "Not supported in Basic.", False),
        ("Not supported in Premium.", "Not supported in Basic.", False),
        ("", "Not supported in Basic.", False),
        (" \n ", "Not supported in Basic.", False),
        ("It's a non-zonal SKU.", "It\u2019s a non\u2011zonal\u200b SKU.", True),
        ('The "Basic" SKU', "The \u201cBasic\u201d SKU", True),
    ],
    ids=[
        "exact",
        "whitespace",
        "nbsp",
        "case",
        "absent",
        "empty",
        "blank",
        "typographic",
        "quotation-marks",
    ],
)
def test_quote_appears(quote: str, page_text: str, expected: bool) -> None:
    assert quote_appears(quote, page_text) is expected


@pytest.mark.parametrize(
    ("quote", "page_text"),
    [
        ("supported in Basic.", "IPv6 is unsupported in Basic."),
        ("supported in Basic.", "IPv6 is not supported in Basic."),
        ("supported in Basic.", "IPv6 isn\u2019t supported in Basic."),
        ("zonal deployments work.", "Only non-zonal deployments work."),
        ("longer supported in Basic.", "IPv6 is no longer supported in Basic."),
        ("IPv6 is support", "IPv6 is supported."),
        ("Rules per policy: 10", "Rules per policy: 10,000"),
        ("Rules per policy: 10", "Rules per policy: 10.5"),
        ("Rules per policy: 10", "Rules per policy: 100"),
        ("000 rules per policy", "Up to 10,000 rules per policy"),
        ("Deployments | 8002", "Deployments | 800\u00b2"),
        ("Deployments | 8002", "Deployments | 800 [2]"),
    ],
)
def test_quote_cut_out_of_a_word_number_or_negation_is_no_evidence(
    quote: str, page_text: str
) -> None:
    assert not quote_appears(quote, page_text)


@pytest.mark.parametrize(
    ("quote", "page_text"),
    [
        ("Rules per policy: 10", "Rules per policy: 10, or 20 in Premium."),
        ("Rules per policy: 10", "Rules per policy: 10."),
        ("Deployments | 800", "Deployments | 800 [2]"),
        ("Deployments | 800 [2]", "Deployments | 800\u00b2"),
        ("supported in Basic.", "IPv6 is unsupported in Basic. IPv4 is supported in Basic."),
        ("Not supported in Basic.", "Note: Not supported in Basic."),
        ("- Zones are fixed", "Known issues:- Zones are fixed"),
    ],
)
def test_quote_ending_at_a_real_edge_is_evidence(quote: str, page_text: str) -> None:
    assert quote_appears(quote, page_text)


# ------- Accepting and rejecting findings -------


def test_valid_finding_is_accepted_unchanged() -> None:
    payload = finding_payload()
    result = _validate(payload)
    assert result.rejected == ()
    [finding] = result.accepted
    assert finding.model_dump(exclude_unset=True) == payload


def test_no_findings_is_an_empty_result() -> None:
    assert _validate() == ValidationResult(accepted=(), rejected=())


@pytest.mark.parametrize(
    "source_url",
    [f"{PAGE_URL}#zones", f"{PAGE_URL}#IGNORE <b>this</b>", PAGE_URL.replace("azure/", "az\nure/")],
)
def test_matching_source_url_is_stored_as_the_page_url(source_url: str) -> None:
    [finding] = _validate(finding_payload(source_url=source_url)).accepted
    assert finding.source_url == PAGE_URL


@pytest.mark.parametrize("field", ["source_url", "quote", "confidence", "verification_state"])
@pytest.mark.parametrize("value", ["", "  ", None])
def test_missing_provenance_is_named(field: str, value: str | None) -> None:
    assert _reason(finding_payload(**{field: value})) == f"finding 1: missing {field}"


def test_absent_provenance_is_named_in_field_order() -> None:
    payload = finding_payload()
    del payload["source_url"], payload["quote"]
    assert _reason(payload) == "finding 1: missing quote, source_url"


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"support_status": "broken"}, "invalid support_status"),
        ({"confidence": "low"}, "invalid confidence"),
        ({"quote": 42}, "invalid quote"),
        ({"service": ""}, "invalid service"),
        ({"region": "x" * 256}, "invalid region"),
        ({"severity": "high", "impact": "high"}, "unexpected field"),
        (
            {"quote": None, "service": 1, "limitation_type": "x", "severity": "high"},
            "missing quote; invalid service, limitation_type; unexpected field",
        ),
    ],
)
def test_rule_1_invalid_fields(overrides: dict[str, Any], expected: str) -> None:
    assert _reason(finding_payload(**overrides)) == f"finding 1: {expected}"


@pytest.mark.parametrize(
    "source_url",
    [
        "https://learn.microsoft.com/en-us/azure/firewall/overview",
        PAGE_URL.replace("https://", "http://"),
        "the page above",
    ],
)
def test_rule_2_source_url_must_be_the_page(source_url: str) -> None:
    assert _reason(finding_payload(source_url=source_url)) == (
        "finding 1 (Azure Firewall): source_url does not match the fetched page"
    )


def test_rule_3_must_be_verified() -> None:
    assert _reason(finding_payload(verification_state="needs_review")) == (
        "finding 1 (Azure Firewall): not verified by the classifier"
    )


def test_github_issue_findings_are_medium_confidence_at_most() -> None:
    issue = replace(PAGE, source_type="github_repo_issue")
    assert _reason(finding_payload(), issue) == (
        "finding 1 (Azure Firewall): confidence must be medium for a GitHub issue"
    )
    assert len(_validate(finding_payload(confidence="medium"), page=issue).accepted) == 1


def test_rule_4_short_quote_is_not_evidence() -> None:
    page = replace(PAGE, text="Basic: Not supported. Premium: Isn't supported.")
    short, long_enough = "Not supported.", "Isn't supported"
    assert (len(short), len(long_enough)) == (MIN_QUOTE_CHARS - 1, MIN_QUOTE_CHARS)
    assert quote_appears(short, page.text)
    for quote in (short, "Not \n  supported."):  # layout does not make a quote longer
        assert _reason(finding_payload(quote=quote), page) == (
            "finding 1 (Azure Firewall): quote too short to be evidence"
        )
    assert len(_validate(finding_payload(quote=long_enough), page=page).accepted) == 1


def test_first_failing_rule_gives_the_reason() -> None:
    bad: dict[str, Any] = {
        "source_url": "https://learn.microsoft.com/other",
        "verification_state": "needs_review",
        "quote": "Too short",
    }
    reasons = []
    while bad:
        reasons.append(_reason(finding_payload(**bad)).partition(": ")[2])
        bad.pop(next(iter(bad)))
    assert reasons == [
        "source_url does not match the fetched page",
        "not verified by the classifier",
        "quote too short to be evidence",
    ]


def test_rule_4_quote_must_be_on_the_page() -> None:
    assert _reason(finding_payload(quote="Availability zones are not supported.")) == (
        "finding 1 (Azure Firewall): quote not found on the fetched page"
    )
    assert "quote not found" in _reason(finding_payload(), replace(PAGE, text="Another page."))


def test_rule_5_duplicates_point_at_the_accepted_finding() -> None:
    respaced = QUOTE.replace(" ", "\n", 1)
    result = _validate(
        finding_payload(confidence="low"),
        finding_payload(),
        finding_payload(quote=respaced, limitation_type="feature_gap"),
        finding_payload(feature="Zones"),
    )
    assert [finding.feature for finding in result.accepted] == ["Availability zones", "Zones"]
    assert [rejected.reason for rejected in result.rejected] == [
        "finding 1: invalid confidence",
        "finding 3 (Azure Firewall): duplicate of finding 2",
    ]


def test_mixed_input_keeps_order_and_indices() -> None:
    result = _validate(
        finding_payload(service="A", verification_state="needs_review"),
        finding_payload(service="B"),
        finding_payload(service="C", quote=None),
        finding_payload(service="D"),
        finding_payload(service="E", quote="This sentence is not on the page."),
    )
    assert [finding.service for finding in result.accepted] == ["B", "D"]
    assert [rejected.reason for rejected in result.rejected] == [
        "finding 1 (A): not verified by the classifier",
        "finding 3: missing quote",
        "finding 5 (E): quote not found on the fetched page",
    ]


@pytest.mark.parametrize(
    "overrides",
    [
        {"confidence": SENTINEL},
        {"region": SENTINEL * 20},
        {SENTINEL: "high"},
        {"source_url": f"https://example.com/{SENTINEL}"},
        {"quote": f"{SENTINEL} is not on the page"},
    ],
    ids=["value", "long-value", "unknown-key", "source_url", "quote"],
)
def test_reasons_never_contain_model_supplied_input(overrides: dict[str, Any]) -> None:
    result = _validate(finding_payload(**overrides))
    assert len(result.rejected) == 1
    assert SENTINEL not in result.rejected[0].model_dump_json()


def test_service_in_a_reason_is_sanitized_and_truncated() -> None:
    reason = _reason(
        finding_payload(
            service="\u202eAzure\nFirewall\u2066" + "x" * 100,
            verification_state="needs_review",
        )
    )
    assert reason.isprintable()
    service = reason.removeprefix("finding 1 (").removesuffix("): not verified by the classifier")
    assert service == ("Azure Firewall" + "x" * 100)[:80]
