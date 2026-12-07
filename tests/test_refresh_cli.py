"""Operator CLI: exit codes and output, never echoing secrets."""

import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from database import DatabaseConfigurationError
from refresh import cli
from refresh.run_guard import GuardDecision
from refresh.settings import RunSettings
from refresh.summary import RejectedFinding, RunSummary, render_summary
from refresh.workflow import RunOutcome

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
