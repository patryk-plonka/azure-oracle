"""Operator command line for the refresh workflow: ``uv run python -m refresh``.

Never echoes database configuration or exception messages: failures are reported by
exception class name only (cf. ``onboarding_cli.OnboardingCliError``).
"""

from __future__ import annotations

import argparse
import io
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from functools import partial

import httpx
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from database import DatabaseConfigurationError, create_session_factory
from refresh.classify_run import make_body
from refresh.claude_code import (
    CLAUDE_BIN_ENV,
    ClaudeCodeClassifier,
    ClaudeCodeUnavailable,
    resolve_claude_binary,
)
from refresh.fetch import PageSource, build_http_client, fetch_page
from refresh.findings import Classifier, PageText
from refresh.models import SOURCE_TYPES
from refresh.settings import (
    MIN_INTERVAL_ENV,
    STALE_RUN_AFTER,
    LlmBackend,
    RefreshConfigError,
    RunSettings,
    resolve_min_interval,
)
from refresh.sources import (
    SourceListError,
    add_source,
    get_source,
    list_sources,
    normalize_url,
    remove_source,
    seed_sources,
)
from refresh.summary import render_summary
from refresh.workflow import RunOutcome, run_refresh

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

SessionFactoryBuilder = Callable[[], Callable[[], Session]]
ClassifierBuilder = Callable[[LlmBackend, Mapping[str, str]], Classifier]
Fetcher = Callable[[httpx.Client, PageSource], PageText]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m refresh",
        description="Refresh AzLimits limitation data from the source list (operator-run).",
    )
    parser.add_argument(
        "--llm-backend",
        choices=[backend.value for backend in LlmBackend],
        default=LlmBackend.CLAUDE_CODE.value,
        help="LLM backend for extraction and classification (default: %(default)s).",
    )
    parser.add_argument(
        "--min-interval-hours",
        type=float,
        default=None,
        help=(
            f"Minimum hours between runs; overrides {MIN_INTERVAL_ENV} (default 24). "
            "0 disables the guard."
        ),
    )
    parser.add_argument(
        "--source-url",
        metavar="URL",
        default=None,
        help="Listed source to fetch and classify (one per run; see `sources list`).",
    )
    commands = parser.add_subparsers(dest="command", required=False, metavar="{sources}")
    sources = commands.add_parser(
        "sources",
        help="Maintain the source list (refresh_sources); never starts a run.",
        description="Maintain the crawl list in refresh_sources. Never starts a refresh run.",
    )
    actions = sources.add_subparsers(dest="sources_command", required=True)
    actions.add_parser("list", help="Print the source list.")
    actions.add_parser(
        "seed",
        help="Add the POC report sources and every sources URL not yet listed (idempotent).",
    )
    add = actions.add_parser("add", help="Add a source (origin: operator).")
    add.add_argument("url", help="https URL of the page; a #fragment is dropped.")
    add.add_argument("--title", required=True, help="Human-readable page title.")
    add.add_argument("--source-type", required=True, choices=SOURCE_TYPES)
    remove = actions.add_parser(
        "remove", help="Remove a source; its limitation records are left alone."
    )
    remove.add_argument("url", help="URL of the entry to remove.")
    return parser


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value is not None else "unknown"


def _stale_hours() -> str:
    return f"{STALE_RUN_AFTER.total_seconds() / 3600:g}h"


def render_outcome(outcome: RunOutcome, backend: LlmBackend) -> tuple[list[str], list[str]]:
    """Return (stdout lines, stderr lines) for a run outcome."""
    out: list[str] = []
    err: list[str] = []
    if outcome.abandoned_run_ids:
        out.append(
            f"Marked {len(outcome.abandoned_run_ids)} abandoned run(s) as failed "
            f"(running longer than {_stale_hours()})."
        )
    if outcome.kind == "completed":
        out.append(f"Refresh run {outcome.run_id} completed (backend: {backend.value}).")
        if outcome.summary is not None:
            out.append(render_summary(outcome.summary))
    elif outcome.kind == "skipped":
        out.append(
            f"Skipped: last run started at {_iso(outcome.decision.last_started_at)}; "
            f"next run allowed at {_iso(outcome.decision.next_allowed_at)}."
        )
    else:
        err.append(f"Refresh run failed ({outcome.error_type}).")
    return out, err


def _sources_action(args: argparse.Namespace, url: str, session: Session) -> tuple[int, list[str]]:
    """Run one ``sources`` action; return (exit code, stdout lines)."""
    if args.sources_command == "list":
        entries = list_sources(session)
        lines = [f"{e.source_type}\t{e.origin}\t{e.url}\t{e.title}" for e in entries]
        return EXIT_OK, [*lines, f"{len(entries)} source(s)."]
    if args.sources_command == "seed":
        result = seed_sources(session)
        headline = (
            f"Seeded source list: added {result.added}, already listed "
            f"{result.already_listed}, skipped {len(result.skipped)}."
        )
        return EXIT_OK, [headline, *(f"  skipped: {reason}" for reason in result.skipped)]
    if args.sources_command == "add":
        added = add_source(session, url, args.title, args.source_type)
        return EXIT_OK, [f"Added {url}." if added else f"Already listed: {url}."]
    if remove_source(session, url):
        return EXIT_OK, [f"Removed {url}."]
    return EXIT_FAILED, [f"Not in the source list: {url}."]


def _run_sources(args: argparse.Namespace, session_factory_builder: SessionFactoryBuilder) -> int:
    """Dispatch ``sources`` actions; invalid input exits 2 before any database access."""
    try:
        url = normalize_url(args.url) if args.sources_command in ("add", "remove") else ""
        with session_factory_builder()() as session:
            code, lines = _sources_action(args, url, session)
    except SourceListError as error:
        print(f"Invalid source: {error}", file=sys.stderr)
        return EXIT_USAGE
    except (DatabaseConfigurationError, SQLAlchemyError) as error:
        print(f"Database unavailable ({type(error).__name__}).", file=sys.stderr)
        return EXIT_FAILED
    for line in lines:
        print(line)
    return code


def build_classifier(backend: LlmBackend, env: Mapping[str, str]) -> Classifier:
    """Return the classifier of the selected backend; each branch checks its own prerequisites."""
    match backend:
        case LlmBackend.CLAUDE_CODE:
            return ClaudeCodeClassifier(resolve_claude_binary(env))


def _run_classification(
    settings: RunSettings,
    source_url: str,
    classifier: Classifier,
    session_factory_builder: SessionFactoryBuilder,
    fetcher: Fetcher,
) -> int:
    """Classify one listed source in a recorded run; an unlisted URL records nothing."""
    try:
        session_factory = session_factory_builder()
        with session_factory() as session:
            entry = get_source(session, source_url)
            if entry is None:
                print(f"Not in the source list: {source_url}.", file=sys.stderr)
                return EXIT_FAILED
            source = PageSource(entry.url, entry.title, entry.source_type)
        try:
            client = build_http_client()
        except (httpx.InvalidURL, ImportError, OSError, ValueError) as error:
            # Proxy and certificate settings; the message can contain proxy credentials.
            print(f"HTTP client configuration error ({type(error).__name__}).", file=sys.stderr)
            return EXIT_USAGE
        with client:
            outcome = run_refresh(
                session_factory,
                settings,
                body=make_body(source, partial(fetcher, client), classifier),
            )
    except (DatabaseConfigurationError, SQLAlchemyError) as error:
        print(f"Database unavailable ({type(error).__name__}).", file=sys.stderr)
        return EXIT_FAILED

    out, err = render_outcome(outcome, settings.llm_backend)
    for line in out:
        print(line)
    for line in err:
        print(line, file=sys.stderr)
    return EXIT_FAILED if outcome.kind == "failed" else EXIT_OK


def _escape_unencodable_output() -> None:
    """Keep a character the console cannot encode from losing the summary of a finished run."""
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="backslashreplace")


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    session_factory_builder: SessionFactoryBuilder = create_session_factory,
    classifier_builder: ClassifierBuilder = build_classifier,
    fetcher: Fetcher = fetch_page,
) -> int:
    _escape_unencodable_output()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_request:
        # argparse exits 2 on usage errors and 0 for --help.
        return exit_request.code if isinstance(exit_request.code, int) else EXIT_USAGE

    # Source-list commands never resolve the run interval or touch refresh_runs.
    if args.command == "sources":
        return _run_sources(args, session_factory_builder)

    # Everything that can be wrong with the request is checked before a run row exists.
    environment = os.environ if env is None else env
    try:
        settings = RunSettings(
            llm_backend=LlmBackend(args.llm_backend),
            min_interval=resolve_min_interval(args.min_interval_hours, environment),
        )
        if args.source_url is None:
            print(
                "A run needs --source-url (one listed source; "
                "see 'python -m refresh sources list').",
                file=sys.stderr,
            )
            return EXIT_USAGE
        source_url = normalize_url(args.source_url)
        classifier = classifier_builder(settings.llm_backend, environment)
    except RefreshConfigError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return EXIT_USAGE
    except SourceListError as error:
        print(f"Invalid source: {error}", file=sys.stderr)
        return EXIT_USAGE
    except ClaudeCodeUnavailable:
        print(f"Claude Code CLI not found (install it or set {CLAUDE_BIN_ENV}).", file=sys.stderr)
        return EXIT_USAGE

    return _run_classification(settings, source_url, classifier, session_factory_builder, fetcher)
