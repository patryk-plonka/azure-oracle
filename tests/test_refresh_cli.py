"""Operator CLI: exit codes and output, never echoing secrets."""

import io
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
import respx
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from database import DatabaseConfigurationError
from models import Limitation, Source
from refresh import cli, workflow
from refresh.claude_code import ClaudeCodeClassifier, ClaudeCodeFailed
from refresh.fetch import FetchHttpError, PageSource
from refresh.findings import Classifier, Finding, PageText
from refresh.models import RefreshSource
from refresh.run_guard import GuardDecision
from refresh.runs import RunStart
from refresh.settings import LlmBackend, RunSettings
from refresh.sources import SeedResult
from refresh.summary import RejectedFinding, RunSummary, render_summary, safe_terminal_text
from refresh.workflow import RunBody, RunOutcome
from tests.conftest import REFRESH_FORBIDDEN_TABLES, WRITE_TARGET
from tests.refresh_fakes import (
    MIXED_REASONS,
    PAGE,
    PAGE_URL,
    QUOTE,
    SOURCE,
    FakeClassifier,
    finding_payload,
    mixed_findings,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SECRET_URL = "postgresql://user:s3cret@host/db"
T0 = datetime(2026, 12, 7, 8, 0, tzinfo=UTC)
RUN_ID = uuid4()


def _no_db() -> Callable[[], Session]:
    def factory() -> Session:
        raise AssertionError("session factory must not be used")

    return factory


def _offline_session() -> Callable[[], Session]:
    # An unbound Session: usable as a context manager, fails on any SQL.
    return Session


def _list_source(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make ``PAGE_URL`` the only listed source, without a database."""
    entry = RefreshSource(
        url=SOURCE.url, title=SOURCE.title, source_type=SOURCE.source_type, origin="operator"
    )
    monkeypatch.setattr(
        cli, "get_source", lambda session, url: entry if url == SOURCE.url else None
    )


def _stub_run(monkeypatch: pytest.MonkeyPatch, outcome: RunOutcome) -> list[RunSettings]:
    seen: list[RunSettings] = []

    def fake_run_refresh(factory: Any, settings: RunSettings, body: RunBody) -> RunOutcome:
        seen.append(settings)
        return outcome

    _list_source(monkeypatch)
    monkeypatch.setattr(cli, "run_refresh", fake_run_refresh)
    return seen


def _main(*argv: str, env: dict[str, str] | None = None) -> int:
    """Run the CLI where neither a database nor a classifier may be needed."""
    return cli.main(list(argv), env={} if env is None else env, session_factory_builder=_no_db)


def _fake_fetch(client: httpx.Client, source: PageSource) -> PageText:
    assert source == SOURCE
    return PAGE


def _run(
    *argv: str,
    classifier: Classifier | None = None,
    fetcher: cli.Fetcher = _fake_fetch,
    session_factory_builder: cli.SessionFactoryBuilder = _offline_session,
) -> int:
    """Run the CLI for ``PAGE_URL`` with a fake classifier and fetcher."""
    return cli.main(
        ["--source-url", PAGE_URL, *argv],
        env={},
        session_factory_builder=session_factory_builder,
        classifier_builder=lambda backend, env: classifier or FakeClassifier(),
        fetcher=fetcher,
    )


def test_completed_run_prints_summary_and_exits_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen = _stub_run(
        monkeypatch,
        RunOutcome(
            kind="completed",
            run_id=RUN_ID,
            decision=GuardDecision(True, None, None),
            summary=RunSummary.empty(),
        ),
    )

    assert _run("--llm-backend", "claude-code") == 0

    out = capsys.readouterr().out
    assert f"Refresh run {RUN_ID} completed (backend: claude-code)." in out
    assert "added:     0" in out
    assert seen[0].min_interval == timedelta(hours=24)


def test_skipped_run_prints_both_timestamps_and_exits_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    decision = GuardDecision(False, T0, T0 + timedelta(hours=24))
    _stub_run(monkeypatch, RunOutcome(kind="skipped", run_id=RUN_ID, decision=decision))

    assert _run() == 0

    out = capsys.readouterr().out
    assert (
        "Skipped: last run started at 2026-12-07T08:00:00+00:00; "
        "next run allowed at 2026-12-08T08:00:00+00:00." in out
    )


def test_abandoned_runs_are_reported_before_the_outcome(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stub_run(
        monkeypatch,
        RunOutcome(
            kind="completed",
            run_id=RUN_ID,
            decision=GuardDecision(True, None, None),
            summary=RunSummary.empty(),
            abandoned_run_ids=(uuid4(), uuid4()),
        ),
    )

    assert _run() == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Marked 2 abandoned run(s) as failed (running longer than 6h)."
    assert lines[1].startswith(f"Refresh run {RUN_ID} completed")


def test_failed_run_prints_class_only_and_exits_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stub_run(
        monkeypatch,
        RunOutcome(
            kind="failed",
            run_id=RUN_ID,
            decision=GuardDecision(True, None, None),
            error_type="RuntimeError",
        ),
    )

    assert _run() == 1

    captured = capsys.readouterr()
    assert "Refresh run failed (RuntimeError)." in captured.err
    assert "secret" not in captured.out + captured.err


def test_unknown_backend_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    assert _main("--llm-backend", "openrouter") == 2
    assert "invalid choice" in capsys.readouterr().err


def test_negative_interval_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    assert _main("--min-interval-hours", "-1") == 2
    assert "--min-interval-hours" in capsys.readouterr().err


def test_invalid_env_interval_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    env = {"REFRESH_MIN_INTERVAL_HOURS": "soon", "DATABASE_URL": SECRET_URL}
    assert _main(env=env) == 2
    captured = capsys.readouterr()
    assert "REFRESH_MIN_INTERVAL_HOURS" in captured.err
    assert "s3cret" not in captured.out + captured.err


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert _main("--help") == 0
    out = capsys.readouterr().out
    assert "--llm-backend" in out
    assert "--min-interval-hours" in out
    assert "--source-url URL" in out


@pytest.mark.parametrize(
    "error",
    [
        OperationalError("SELECT 1", {}, Exception(f"could not connect to {SECRET_URL}")),
        DatabaseConfigurationError(f"bad url {SECRET_URL}"),
    ],
)
def test_database_errors_never_echo_url_or_password(
    error: Exception, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing_builder() -> Callable[[], Session]:
        raise error

    assert _run(session_factory_builder=failing_builder) == 1

    captured = capsys.readouterr()
    assert f"Database unavailable ({type(error).__name__})." in captured.err
    combined = captured.out + captured.err
    assert "s3cret" not in combined
    assert SECRET_URL not in combined


def test_render_summary_lists_rejections() -> None:
    summary = RunSummary(
        added=1,
        rejected=[
            RejectedFinding(reason="missing quote", source_url="https://learn.microsoft.com/x"),
            RejectedFinding(reason="missing confidence"),
        ],
    )
    text = render_summary(summary)
    assert "added:     1" in text
    assert "rejected:  2" in text
    assert "    - missing quote (https://learn.microsoft.com/x)" in text
    assert "    - missing confidence" in text


def test_render_summary_without_a_source_is_unchanged() -> None:
    assert render_summary(RunSummary.empty()) == (
        "Run summary:\n"
        "  added:     0\n"
        "  changed:   0\n"
        "  unchanged: 0\n"
        "  deleted:   0\n"
        "  rejected:  0"
    )


def test_safe_terminal_text_leaves_one_printable_line() -> None:
    hostile = "\x1b]0;pwned\x07Azure\n\x1b[2JFirewall\x9b31m \u202etxt\u2066"
    assert safe_terminal_text(hostile) == "Azure Firewall31m txt"


def test_render_summary_lists_source_and_accepted_findings() -> None:
    hostile = finding_payload(
        service="Azure\nFirewall\u202e",
        quote=f"{QUOTE}\n{'x' * 100}",
        feature=None,
        region="",
        workaround=f"Run\n{'y' * 100}\u202e",
    )
    summary = RunSummary(
        sources=[PAGE_URL],
        findings=[Finding.model_validate(p) for p in (finding_payload(details="D"), hostile)],
        rejected=[RejectedFinding(reason="finding 3: missing quote", source_url=PAGE_URL)],
    )

    text = render_summary(summary)

    assert all(line.isprintable() for line in text.splitlines())
    assert text.splitlines() == [
        "Run summary:",
        f"  source:    {PAGE_URL}",
        "  accepted:  2 (not applied: classification preview)",
        f'    + Azure Firewall | known_issue | behavior | high | "{QUOTE}"',
        "      feature: Availability zones; details: D",
        f'    + Azure Firewall | known_issue | behavior | high | "{QUOTE} {"x" * 39}…"',
        f"      workaround: Run {'y' * 96}…",
        "  added:     0",
        "  changed:   0",
        "  unchanged: 0",
        "  deleted:   0",
        "  rejected:  1",
        f"    - finding 3: missing quote ({PAGE_URL})",
    ]
    # Stored values are not altered, and the stored summary round-trips.
    assert summary.findings[1].quote.endswith("x" * 100)
    assert RunSummary.model_validate_json(summary.model_dump_json()) == summary


def test_render_summary_reports_a_source_without_findings() -> None:
    text = render_summary(RunSummary(sources=[PAGE_URL]))
    assert "  accepted:  0 (not applied: classification preview)" in text


def test_python_m_refresh_help_lists_every_flag() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "refresh", "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0
    assert "--llm-backend" in result.stdout
    assert "--min-interval-hours" in result.stdout
    assert "--source-url" in result.stdout


# ------- Classification runs (no database) -------


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[RunSummary | str]:
    """Run the real lifecycle without a database: collects each finish (summary) or failure."""
    results: list[RunSummary | str] = []
    start = RunStart(run_id=RUN_ID, decision=GuardDecision(True, None, None), abandoned_run_ids=())
    _list_source(monkeypatch)
    monkeypatch.setattr(workflow, "begin_run", lambda session, settings, now: start)
    monkeypatch.setattr(
        workflow, "finish_run", lambda session, run_id, summary, now: results.append(summary)
    )
    monkeypatch.setattr(
        workflow,
        "fail_run",
        lambda session, run_id, error, now: results.append(type(error).__name__),
    )
    return results


def test_run_prints_accepted_and_rejected_findings(
    recorded: list[RunSummary | str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(classifier=FakeClassifier(mixed_findings())) == 0

    accepted = f'    + Azure Firewall | known_issue | behavior | high | "{QUOTE}"'
    assert capsys.readouterr().out.splitlines() == [
        f"Refresh run {RUN_ID} completed (backend: claude-code).",
        "Run summary:",
        f"  source:    {PAGE_URL}",
        "  accepted:  2 (not applied: classification preview)",
        accepted,
        "      feature: Availability zones",
        accepted,
        "      feature: Zone redundancy",
        "  added:     0",
        "  changed:   0",
        "  unchanged: 0",
        "  deleted:   0",
        "  rejected:  3",
        *(f"    - {reason} ({PAGE_URL})" for reason in MIXED_REASONS),
    ]
    assert len(recorded) == 1


def test_source_url_fragment_is_dropped_before_the_lookup(
    recorded: list[RunSummary | str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run("--source-url", f" {PAGE_URL}#known-issues ") == 0
    assert f"  source:    {PAGE_URL}\n" in capsys.readouterr().out


def test_classifier_failure_prints_the_class_name_only(
    recorded: list[RunSummary | str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(classifier=FakeClassifier(error=ClaudeCodeFailed(f"stderr: {SECRET_URL}"))) == 1

    captured = capsys.readouterr()
    assert captured.err == "Refresh run failed (ClaudeCodeFailed).\n"
    assert captured.out == ""
    assert recorded == ["ClaudeCodeFailed"]


def test_missing_source_url_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    assert _main() == 2
    assert capsys.readouterr().err == (
        "A run needs --source-url (one listed source; see 'python -m refresh sources list').\n"
    )


def test_invalid_source_url_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    assert _main("--source-url", "http://learn.microsoft.com/page") == 2
    assert capsys.readouterr().err.startswith("Invalid source: URL must use https")


def test_missing_claude_binary_exits_two_before_any_database_access(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def unused_builder() -> Callable[[], Session]:
        raise AssertionError("session factory must not be built")

    monkeypatch.setattr(shutil, "which", lambda name: None)

    argv = ["--source-url", PAGE_URL]
    assert cli.main(argv, env={}, session_factory_builder=unused_builder) == 2

    assert capsys.readouterr().err == (
        "Claude Code CLI not found (install it or set REFRESH_CLAUDE_BIN).\n"
    )


def test_build_classifier_uses_the_configured_binary(tmp_path: Path) -> None:
    binary = tmp_path / "claude.exe"
    binary.write_text("")
    binary.chmod(0o755)
    classifier = cli.build_classifier(LlmBackend.CLAUDE_CODE, {"REFRESH_CLAUDE_BIN": str(binary)})
    assert isinstance(classifier, ClaudeCodeClassifier)
    assert classifier.binary == str(binary)


def test_unlisted_source_exits_one_without_a_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "get_source", lambda session, url: None)
    monkeypatch.setattr(cli, "run_refresh", lambda *args, **kwargs: pytest.fail("run started"))

    assert _run() == 1

    captured = capsys.readouterr()
    assert captured.err == f"Not in the source list: {PAGE_URL}.\n"
    assert captured.out == ""


@pytest.mark.parametrize(
    ("name", "value", "error"),
    [
        ("HTTPS_PROXY", "http://user:s3cr#et@proxy:8080", "InvalidURL"),
        ("HTTPS_PROXY", "socks5://user:s3cr@proxy:1080", "ImportError"),
        ("SSL_CERT_FILE", "/nonexistent/s3cr.pem", "FileNotFoundError"),
    ],
)
def test_http_client_configuration_error_exits_two_without_a_run(
    name: str,
    value: str,
    error: str,
    recorded: list[RunSummary | str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("https_proxy", raising=False)
    monkeypatch.setenv(name, value)

    assert _run() == 2

    captured = capsys.readouterr()
    assert captured.err == f"HTTP client configuration error ({error}).\n"
    assert captured.out == ""
    assert recorded == []


def test_output_survives_a_console_that_cannot_encode_it(
    recorded: list[RunSummary | str], monkeypatch: pytest.MonkeyPatch
) -> None:
    console = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", console)
    quote = "Traffic from spoke \u2192 hub isn't supported."

    def fetcher(client: httpx.Client, source: PageSource) -> PageText:
        return PageText(source.url, source.title, source.source_type, quote)

    assert _run(classifier=FakeClassifier([finding_payload(quote=quote)]), fetcher=fetcher) == 0

    console.flush()
    printed = console.buffer.getvalue().decode("cp1252")  # type: ignore[attr-defined]
    assert "Traffic from spoke \\u2192 hub isn't supported." in printed


def test_sources_commands_need_no_claude_binary(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(cli, "list_sources", lambda session: [])
    assert _sources("list") == 0
    assert capsys.readouterr().out == "0 source(s).\n"


# ------- Classification runs (PostgreSQL) -------

PAGE_HTML = (
    f"<main><h1>Known issues</h1><table><tr><td>Zones</td><td>{QUOTE}</td></tr></table></main>"
)


@pytest.fixture
def listed_database(clean_test_database: Engine) -> Engine:
    """A database with ``PAGE_URL`` listed and one stored limitation record."""
    with Session(clean_test_database) as session, session.begin():
        session.add(
            RefreshSource(
                url=SOURCE.url,
                title=SOURCE.title,
                source_type=SOURCE.source_type,
                origin="operator",
            )
        )
        source = Source(id=uuid4(), url=SOURCE.url, title="Stored title", source_type="learn_docs")
        session.add(source)
        session.flush()
        session.add(
            Limitation(
                id="fw-001",
                source_id=source.id,
                service="Azure Firewall",
                support_status="known_issue",
                limitation_type="behavior",
                quote="A stored quote.",
                confidence="high",
                verification_state="verified",
                verified_at=T0,
            )
        )
    return clean_test_database


def _rows(engine: Engine, table: str) -> list[dict[str, Any]]:
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(text(f"SELECT * FROM {table}")).mappings()]


def _limitation_data(engine: Engine) -> list[list[dict[str, Any]]]:
    return [_rows(engine, table) for table in ("sources", "limitations", "refresh_sources")]


def _bound(engine: Engine) -> cli.SessionFactoryBuilder:
    return lambda: sessionmaker(bind=engine, expire_on_commit=False)


@respx.mock
def test_cli_run_records_findings_and_writes_only_refresh_runs(
    listed_database: Engine, captured_sql: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    respx.get(PAGE_URL).mock(
        return_value=httpx.Response(200, headers={"content-type": "text/html"}, text=PAGE_HTML)
    )
    classifier = FakeClassifier(mixed_findings())
    asked: list[tuple[LlmBackend, Mapping[str, str]]] = []

    def builder(backend: LlmBackend, env: Mapping[str, str]) -> Classifier:
        asked.append((backend, env))
        return classifier

    before = _limitation_data(listed_database)
    captured_sql.clear()  # fixture data setup is not the workflow

    # The default fetcher, with its HTTP mocked.
    code = cli.main(
        ["--llm-backend", "claude-code", "--min-interval-hours", "0", "--source-url", PAGE_URL],
        env={"A": "b"},
        session_factory_builder=_bound(listed_database),
        classifier_builder=builder,
    )
    statements = list(captured_sql)

    assert code == 0
    assert "  accepted:  2 (not applied: classification preview)" in capsys.readouterr().out
    assert asked == [(LlmBackend.CLAUDE_CODE, {"A": "b"})]
    assert [page.text for page in classifier.pages] == [f"Known issues\nZones | {QUOTE}"]

    [run] = _rows(listed_database, "refresh_runs")
    assert (run["status"], run["error_type"]) == ("succeeded", None)
    summary = RunSummary.model_validate_json(run["summary_json"])
    assert summary.sources == [PAGE_URL]
    assert [f.model_dump(exclude_unset=True, exclude_none=True) for f in summary.findings] == [
        finding_payload(),
        finding_payload(feature="Zone redundancy"),
    ]
    assert [rejected.reason for rejected in summary.rejected] == MIXED_REASONS

    assert _limitation_data(listed_database) == before
    written = {match.lower() for s in statements for match in WRITE_TARGET.findall(s)}
    assert written == {"refresh_runs"}
    for statement in statements:
        for table in (*REFRESH_FORBIDDEN_TABLES, "sources", "limitations"):
            assert not re.search(rf"\b{table}\b", statement.lower()), (table, statement)


def test_cli_run_records_a_failed_fetch_by_class_name(
    listed_database: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing_fetch(client: httpx.Client, source: PageSource) -> PageText:
        raise FetchHttpError(f"503 from {SECRET_URL}")

    before = _limitation_data(listed_database)

    assert _run(fetcher=failing_fetch, session_factory_builder=_bound(listed_database)) == 1

    captured = capsys.readouterr()
    assert captured.err == "Refresh run failed (FetchHttpError).\n"
    [run] = _rows(listed_database, "refresh_runs")
    assert (run["status"], run["error_type"]) == ("failed", "FetchHttpError")
    assert run["summary_json"] is None
    assert _limitation_data(listed_database) == before


def test_cli_unlisted_source_records_no_run(
    clean_test_database: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(session_factory_builder=_bound(clean_test_database)) == 1
    assert "Not in the source list" in capsys.readouterr().err
    assert _rows(clean_test_database, "refresh_runs") == []


def test_cli_against_database_completes_then_skips(
    listed_database: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    # Default session factory: DATABASE_URL points at TEST_DATABASE_URL (tests/conftest.py).
    fetched: list[str] = []

    def fetcher(client: httpx.Client, source: PageSource) -> PageText:
        fetched.append(source.url)
        return PAGE

    def run() -> int:
        return cli.main(
            ["--llm-backend", "claude-code", "--source-url", PAGE_URL],
            env={},
            classifier_builder=lambda backend, env: FakeClassifier(),
            fetcher=fetcher,
        )

    assert run() == 0
    assert "completed (backend: claude-code)." in capsys.readouterr().out

    assert run() == 0
    assert capsys.readouterr().out.startswith("Skipped: last run started at ")
    assert fetched == [PAGE_URL]


# ------- sources subcommands -------

SOURCE_URL = "https://learn.microsoft.com/en-us/azure/app-service/overview-hosting-plans"


def _sources(*argv: str, env: dict[str, str] | None = None) -> int:
    return cli.main(
        ["sources", *argv],
        env={} if env is None else env,
        session_factory_builder=_offline_session,
    )


def test_sources_seed_prints_counts(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        cli, "seed_sources", lambda session: SeedResult(added=15, already_listed=0, skipped=())
    )

    assert _sources("seed") == 0

    assert capsys.readouterr().out == (
        "Seeded source list: added 15, already listed 0, skipped 0.\n"
    )


def test_sources_seed_lists_skip_reasons(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    skipped = ("URL must use https: http://x.example",)
    monkeypatch.setattr(
        cli, "seed_sources", lambda session: SeedResult(added=1, already_listed=2, skipped=skipped)
    )

    assert _sources("seed") == 0

    out = capsys.readouterr().out
    assert "added 1, already listed 2, skipped 1." in out
    assert "  skipped: URL must use https: http://x.example\n" in out


def test_sources_list_prints_entries_and_total(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    entry = RefreshSource(
        url=SOURCE_URL, title="App Service plans", source_type="learn_docs", origin="operator"
    )
    monkeypatch.setattr(cli, "list_sources", lambda session: [entry])

    assert _sources("list") == 0

    assert capsys.readouterr().out == (
        f"learn_docs\toperator\t{SOURCE_URL}\tApp Service plans\n1 source(s).\n"
    )


@pytest.mark.parametrize(("added", "message"), [(True, "Added"), (False, "Already listed:")])
def test_sources_add_reports_normalized_url(
    added: bool, message: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[tuple[str, str, str]] = []

    def fake_add(session: Session, url: str, title: str, source_type: str) -> bool:
        calls.append((url, title, source_type))
        return added

    monkeypatch.setattr(cli, "add_source", fake_add)

    assert (
        _sources("add", f"{SOURCE_URL}#limits", "--title", "Plans", "--source-type", "learn_docs")
        == 0
    )

    assert capsys.readouterr().out == f"{message} {SOURCE_URL}.\n"
    assert calls == [(SOURCE_URL, "Plans", "learn_docs")]


def test_sources_remove_known_and_unknown(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "remove_source", lambda session, url: url == SOURCE_URL)

    assert _sources("remove", SOURCE_URL) == 0
    assert capsys.readouterr().out == f"Removed {SOURCE_URL}.\n"

    assert _sources("remove", "https://unknown.example/page") == 1
    assert "Not in the source list: https://unknown.example/page." in capsys.readouterr().out


def test_sources_invalid_input_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    assert _sources("add", "ftp://x", "--title", "t", "--source-type", "learn_docs") == 2
    assert capsys.readouterr().err.startswith("Invalid source: ")

    assert _sources("add", SOURCE_URL, "--title", "t", "--source-type", "blog_post") == 2
    assert "invalid choice" in capsys.readouterr().err

    assert _sources("remove", "not a url") == 2
    assert capsys.readouterr().err.startswith("Invalid source: ")

    assert _sources("add", "https://[x", "--title", "t", "--source-type", "learn_docs") == 2
    assert capsys.readouterr().err.startswith("Invalid source: ")

    assert _sources() == 2  # a sources action is required


def test_sources_list_ignores_invalid_interval_env(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "list_sources", lambda session: [])

    assert _sources("list", env={"REFRESH_MIN_INTERVAL_HOURS": "soon"}) == 0
    assert capsys.readouterr().out == "0 source(s).\n"


@pytest.mark.parametrize(
    "argv",
    [
        ["list"],
        ["seed"],
        ["add", SOURCE_URL, "--title", "t", "--source-type", "learn_docs"],
        ["remove", SOURCE_URL],
    ],
)
def test_sources_database_errors_never_echo_url_or_password(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    def failing_builder() -> Callable[[], Session]:
        raise OperationalError("SELECT 1", {}, Exception(f"could not connect to {SECRET_URL}"))

    assert cli.main(["sources", *argv], env={}, session_factory_builder=failing_builder) == 1

    captured = capsys.readouterr()
    assert "Database unavailable (OperationalError)." in captured.err
    assert "s3cret" not in captured.out + captured.err


def test_python_m_refresh_sources_help_lists_actions() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "refresh", "sources", "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0
    for action in ("list", "seed", "add", "remove"):
        assert action in result.stdout


def test_cli_sources_against_database_never_records_a_run(
    clean_test_database: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["sources", "seed"], env={}) == 0
    assert "added 15, already listed 0, skipped 0." in capsys.readouterr().out

    assert cli.main(["sources", "list"], env={}) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == "15 source(s)."
    assert len(lines) == 16
    assert all("\tpoc_report\thttps://" in line for line in lines[:-1])

    assert cli.main(["sources", "seed"], env={}) == 0
    assert "added 0, already listed 15" in capsys.readouterr().out

    with clean_test_database.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM refresh_runs")).scalar_one() == 0
