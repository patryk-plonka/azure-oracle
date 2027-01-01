"""The S-03 run body: fetch one page, classify it, validate the findings, apply nothing.

Opens no database session. Failures propagate, so ``run_refresh`` records the run as
failed with the exception class name.
"""

from __future__ import annotations

from collections.abc import Callable

from refresh.fetch import PageSource
from refresh.findings import Classifier, PageText
from refresh.settings import RunSettings
from refresh.summary import RunSummary
from refresh.validation import validate_findings
from refresh.workflow import RunBody

PageFetcher = Callable[[PageSource], PageText]


def classify_source(source: PageSource, fetch: PageFetcher, classifier: Classifier) -> RunSummary:
    """Return the accepted and rejected findings of one source; the counts stay zero."""
    page = fetch(source)
    result = validate_findings(classifier.classify(page), page)
    return RunSummary(
        sources=[page.url], findings=list(result.accepted), rejected=list(result.rejected)
    )


def make_body(source: PageSource, fetch: PageFetcher, classifier: Classifier) -> RunBody:
    """Adapt :func:`classify_source` to the ``run_refresh`` body seam."""

    def body(settings: RunSettings) -> RunSummary:
        return classify_source(source, fetch, classifier)

    return body
