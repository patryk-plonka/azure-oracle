"""The classification run body with fakes: no LLM, no network, no database."""

from datetime import timedelta

import pytest

from refresh.classify_run import classify_source, make_body
from refresh.claude_code import ClaudeCodeFailed
from refresh.fetch import FetchError, FetchHttpError, PageSource
from refresh.findings import ClassifierError, PageText
from refresh.settings import LlmBackend, RunSettings
from tests.refresh_fakes import (
    MIXED_REASONS,
    PAGE,
    PAGE_URL,
    SOURCE,
    FakeClassifier,
    mixed_findings,
)

SETTINGS = RunSettings(llm_backend=LlmBackend.CLAUDE_CODE, min_interval=timedelta(0))


def _fetch(source: PageSource) -> PageText:
    assert source == SOURCE
    return PAGE


def test_summary_holds_the_source_and_both_kinds_of_findings() -> None:
    classifier = FakeClassifier(mixed_findings())

    summary = classify_source(SOURCE, _fetch, classifier)

    assert classifier.pages == [PAGE]
    assert summary.sources == [PAGE_URL]
    assert [f.feature for f in summary.findings] == ["Availability zones", "Zone redundancy"]
    assert [r.reason for r in summary.rejected] == MIXED_REASONS
    assert {r.source_url for r in summary.rejected} == {PAGE_URL}
    assert (summary.added, summary.changed, summary.unchanged, summary.deleted) == (0, 0, 0, 0)


def test_page_without_findings_still_names_the_source() -> None:
    summary = classify_source(SOURCE, _fetch, FakeClassifier())
    assert (summary.sources, summary.findings, summary.rejected) == ([PAGE_URL], [], [])


def test_body_adapts_to_the_run_seam() -> None:
    body = make_body(SOURCE, _fetch, FakeClassifier(mixed_findings()))
    assert body(SETTINGS) == classify_source(SOURCE, _fetch, FakeClassifier(mixed_findings()))


def test_fetch_error_propagates_before_classifying() -> None:
    def failing_fetch(source: PageSource) -> PageText:
        raise FetchHttpError("status 503")

    classifier = FakeClassifier()
    with pytest.raises(FetchError):
        make_body(SOURCE, failing_fetch, classifier)(SETTINGS)
    assert classifier.pages == []


def test_classifier_error_propagates() -> None:
    classifier = FakeClassifier(error=ClaudeCodeFailed("exit 1"))
    with pytest.raises(ClassifierError):
        make_body(SOURCE, _fetch, classifier)(SETTINGS)
