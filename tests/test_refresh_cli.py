"""Operator CLI: exit codes and output, never echoing secrets."""

import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from database import DatabaseConfigurationError
from refresh import cli
from refresh.findings import Finding
from refresh.models import RefreshSource
from refresh.run_guard import GuardDecision
from refresh.settings import RunSettings
from refresh.sources import SeedResult
from refresh.summary import RejectedFinding, RunSummary, render_summary
from refresh.workflow import RunOutcome
from tests.refresh_fakes import PAGE_URL, QUOTE, finding_payload

REPO_ROOT = Path(__file__).resolve().parent.parent
SECRET_URL = "postgresql://user:s3cret@host/db"
T0 = datetime(2026, 12, 7, 8, 0, tzinfo=UTC)
RUN_ID = uuid4()


def _no_db() -> Callable[[], Session]:
    def factory() -> Session:
        raise AssertionError("session factory must not be used")

    return factory


def _stub_run(monkeypatch: pytest.MonkeyPatch, outcome: RunOutcome) -> list[RunSettings]:
    seen: list[RunSettings] = []

    def fake_run_refresh(factory: Any, settings: RunSettings) -> RunOutcome:
        seen.append(settings)
        return outcome

    monkeypatch.setattr(cli, "run_refresh", fake_run_refresh)
    return seen


def _main(*argv: str, env: dict[str, str] | None = None) -> int:
    return cli.main(list(argv), env={} if env is None else env, session_factory_builder=_no_db)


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

    assert _main("--llm-backend", "claude-code") == 0

    out = capsys.readouterr().out
    assert f"Refresh run {RUN_ID} completed (backend: claude-code)." in out
    assert "added:     0" in out
    assert seen[0].min_interval == timedelta(hours=24)


def test_skipped_run_prints_both_timestamps_and_exits_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    decision = GuardDecision(False, T0, T0 + timedelta(hours=24))
    _stub_run(monkeypatch, RunOutcome(kind="skipped", run_id=RUN_ID, decision=decision))

    assert _main() == 0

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

    assert _main() == 0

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

    assert _main() == 1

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

    assert cli.main([], env={}, session_factory_builder=failing_builder) == 1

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


def test_render_summary_lists_source_and_accepted_findings() -> None:
    hostile = finding_payload(
        service="\x1b]0;pwned\x07Azure\nFirewall\x9b31m", quote=f"\x1b[2J{QUOTE}\n{'x' * 100}"
    )
    summary = RunSummary(
        sources=[PAGE_URL],
        findings=[Finding.model_validate(p) for p in (finding_payload(), hostile)],
        rejected=[RejectedFinding(reason="finding 3: missing quote", source_url=PAGE_URL)],
    )

    text = render_summary(summary)

    assert all(line.isprintable() for line in text.splitlines())
    assert text.splitlines() == [
        "Run summary:",
        f"  source:    {PAGE_URL}",
        "  accepted:  2 (not applied: classification preview)",
        f'    + Azure Firewall | known_issue | behavior | high | "{QUOTE}"',
        f'    + Azure Firewall31m | known_issue | behavior | high | "{QUOTE} {"x" * 39}…"',
        "  added:     0",
        "  changed:   0",
        "  unchanged: 0",
        "  deleted:   0",
        "  rejected:  1",
        f"    - finding 3: missing quote ({PAGE_URL})",
    ]
    # Stored values are not altered, and the stored summary round-trips.
    assert summary.findings[1].quote.startswith("\x1b[2J")
    assert RunSummary.model_validate_json(summary.model_dump_json()) == summary


def test_render_summary_reports_a_source_without_findings() -> None:
    text = render_summary(RunSummary(sources=[PAGE_URL]))
    assert "  accepted:  0 (not applied: classification preview)" in text


def test_python_m_refresh_help_lists_both_flags() -> None:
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


def test_cli_against_database_completes_then_skips(
    clean_test_database: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    # Default builder: DATABASE_URL points at TEST_DATABASE_URL (tests/conftest.py).
    assert cli.main(["--llm-backend", "claude-code"], env={}) == 0
    assert "completed (backend: claude-code)." in capsys.readouterr().out

    assert cli.main(["--llm-backend", "claude-code"], env={}) == 0
    assert capsys.readouterr().out.startswith("Skipped: last run started at ")


# ------- sources subcommands -------

SOURCE_URL = "https://learn.microsoft.com/en-us/azure/app-service/overview-hosting-plans"


def _offline_session() -> Callable[[], Session]:
    # An unbound Session: usable as a context manager, fails on any SQL.
    return Session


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
