"""Claude Code backend with a fake command runner: no subprocess, no LLM, no database."""

import json
import os
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from refresh.claude_code import (
    SYSTEM_PROMPT,
    ClaudeCodeClassifier,
    ClaudeCodeFailed,
    ClaudeCodeOutputInvalid,
    ClaudeCodeUnavailable,
    CompletedText,
    resolve_claude_binary,
    subprocess_runner,
)
from refresh.findings import (
    CONFIDENCES,
    LIMITATION_TYPES,
    SUPPORT_STATUSES,
    VERIFICATION_STATES,
    finding_json_schema,
)
from tests.refresh_fakes import PAGE, PAGE_URL, finding_payload

REPO_ROOT = Path(__file__).resolve().parent.parent
SECRET = "s3cret-value"
STRIPPED_ENV = (
    "DATABASE_URL",
    "TEST_DATABASE_URL",
    "TOKEN_HASH_SALT",
    "GITHUB_OAUTH_CLIENT_ID",
    "GITHUB_OAUTH_CLIENT_SECRET",
    "RAILWAY_TOKEN",
    "AZLIMITS_API_TOKEN",
    "OPENROUTER_API_KEY",
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "PGPASSWORD",
    "REFRESH_MIN_INTERVAL_HOURS",
    "REFRESH_CLAUDE_BIN",
)


def _envelope(**overrides: Any) -> str:
    envelope: dict[str, Any] = {
        "type": "result",
        "is_error": False,
        "result": "",
        "structured_output": {"findings": [finding_payload()]},
    }
    return json.dumps(envelope | overrides)


@dataclass
class FakeRunner:
    stdout: str = field(default_factory=_envelope)
    returncode: int = 0
    error: Exception | None = None
    args: list[str] = field(default_factory=list)
    stdin: str = ""
    env: dict[str, str] = field(default_factory=dict)
    cwd: Path = REPO_ROOT
    cwd_contents: list[Path] | None = None
    timeout: float = 0.0

    def __call__(
        self, args: Sequence[str], stdin: str, env: Mapping[str, str], cwd: Path, timeout: float
    ) -> CompletedText:
        self.args, self.stdin, self.env = list(args), stdin, dict(env)
        self.cwd, self.cwd_contents, self.timeout = cwd, list(cwd.iterdir()), timeout
        if self.error is not None:
            raise self.error
        return CompletedText(returncode=self.returncode, stdout=self.stdout)


def _classifier(runner: FakeRunner) -> ClaudeCodeClassifier:
    return ClaudeCodeClassifier("/opt/claude", runner)


# ------- Invocation -------


def test_argv_is_headless_isolated_and_schema_constrained() -> None:
    runner = FakeRunner()
    _classifier(runner).classify(PAGE)

    args = runner.args
    assert args[:2] == ["/opt/claude", "-p"]
    assert args[args.index("--output-format") + 1] == "json"
    assert args[args.index("--tools") + 1] == ""
    assert args[args.index("--system-prompt") + 1] == SYSTEM_PROMPT
    assert {"--safe-mode", "--strict-mcp-config", "--no-session-persistence"} <= set(args)
    assert not {"--bare", "--mcp-config", "--dangerously-skip-permissions"} & set(args)
    schema = json.loads(args[args.index("--json-schema") + 1])
    assert schema == finding_json_schema()
    assert "findings" in schema["properties"]
    assert runner.timeout == 900.0


def test_page_is_sent_on_stdin_and_never_in_argv() -> None:
    runner = FakeRunner()
    _classifier(runner).classify(PAGE)

    assert f"<page>\n{PAGE.text}\n</page>" in runner.stdin
    assert f"Source URL: {PAGE_URL}\n" in runner.stdin
    assert "Source type: learn_troubleshoot\n" in runner.stdin
    assert not any(PAGE.text in arg or PAGE_URL in arg for arg in runner.args)
    # Windows limits a whole command line to about 32,000 characters.
    assert sum(len(arg) + 3 for arg in runner.args) < 16_000


def test_application_secrets_are_stripped_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in STRIPPED_ENV:
        monkeypatch.setenv(name, SECRET)
    monkeypatch.setenv("UNRELATED_SETTING", "kept")
    runner = FakeRunner()
    _classifier(runner).classify(PAGE)

    assert not set(STRIPPED_ENV) & set(runner.env)
    assert SECRET not in runner.env.values()
    assert runner.env["UNRELATED_SETTING"] == "kept"
    assert runner.env["PATH"] == os.environ["PATH"]


def test_file_mentions_in_the_page_are_never_expanded(monkeypatch: pytest.MonkeyPatch) -> None:
    # "@/path" in a prompt becomes that file's content, even with --tools "" and --safe-mode.
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_ATTACHMENTS", "0")
    runner = FakeRunner()
    _classifier(runner).classify(PAGE)

    assert runner.env["CLAUDE_CODE_DISABLE_ATTACHMENTS"] == "1"
    settings = json.loads(runner.args[runner.args.index("--settings") + 1])
    assert settings == {"permissions": {"deny": ["Read"]}}


def test_runs_in_an_empty_temporary_directory() -> None:
    runner = FakeRunner()
    _classifier(runner).classify(PAGE)

    assert runner.cwd_contents == []
    assert runner.cwd != REPO_ROOT
    assert REPO_ROOT not in runner.cwd.parents
    assert not runner.cwd.exists()


def test_subprocess_runner_returns_output_without_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], dict[str, Any]]] = []

    def fake_run(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 3, stdout="out", stderr=SECRET)

    monkeypatch.setattr(subprocess, "run", fake_run)

    completed = subprocess_runner(("claude", "-p"), "input", {"A": "b"}, Path("/tmp/x"), 5.0)

    assert completed == CompletedText(returncode=3, stdout="out")
    [(args, kwargs)] = calls
    assert args == ["claude", "-p"]
    assert (kwargs["input"], kwargs["env"], kwargs["timeout"]) == ("input", {"A": "b"}, 5.0)
    assert (kwargs["cwd"], kwargs["encoding"]) == (Path("/tmp/x"), "utf-8")
    assert kwargs["capture_output"] is True
    assert "shell" not in kwargs


# ------- Output -------


def test_structured_output_is_returned_unvalidated() -> None:
    findings = [finding_payload(), {"anything": ["goes", 1, None]}]
    runner = FakeRunner(stdout=_envelope(structured_output={"findings": findings}))
    assert _classifier(runner).classify(PAGE).findings == findings


@pytest.mark.parametrize(
    "runner",
    [
        FakeRunner(returncode=1),
        FakeRunner(stdout=_envelope(is_error=True)),
        FakeRunner(stdout=_envelope(is_error=True, structured_output=None)),
        FakeRunner(error=subprocess.TimeoutExpired(["claude"], 900.0, output=SECRET)),
    ],
    ids=["exit-code", "is-error", "is-error-without-output", "timeout"],
)
def test_failed_session_raises_claude_code_failed(runner: FakeRunner) -> None:
    with pytest.raises(ClaudeCodeFailed) as raised:
        _classifier(runner).classify(PAGE)
    assert SECRET not in str(raised.value)
    assert not runner.cwd.exists()


@pytest.mark.parametrize(
    "stdout",
    [
        "",
        "I could not do that.",
        "[]",
        json.dumps({"structured_output": {"findings": []}}),
        _envelope(structured_output=None),
        json.dumps({"is_error": False, "result": json.dumps({"findings": []})}),
        _envelope(structured_output={}),
        _envelope(structured_output={"findings": "none"}),
        _envelope(structured_output={"findings": ["text"]}),
    ],
    ids=[
        "empty",
        "free-text",
        "not-an-object",
        "no-is-error",
        "null-output",
        "findings-only-in-result",
        "no-findings",
        "findings-not-a-list",
        "finding-not-an-object",
    ],
)
def test_unexpected_output_raises_output_invalid(stdout: str) -> None:
    with pytest.raises(ClaudeCodeOutputInvalid):
        _classifier(FakeRunner(stdout=stdout)).classify(PAGE)


# ------- Binary lookup -------


def test_binary_is_looked_up_on_path_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def fake_which(name: str) -> str:
        asked.append(name)
        return os.path.join("bin", "claude")

    monkeypatch.setattr(shutil, "which", fake_which)
    assert resolve_claude_binary({}) == os.path.abspath(os.path.join("bin", "claude"))
    assert resolve_claude_binary({"REFRESH_CLAUDE_BIN": "  "})
    assert asked == ["claude", "claude"]


def test_binary_override_is_honoured(tmp_path: Path) -> None:
    binary = tmp_path / "my-claude.exe"
    binary.write_text("")
    binary.chmod(0o755)
    assert resolve_claude_binary({"REFRESH_CLAUDE_BIN": str(binary)}) == str(binary)
    with pytest.raises(ClaudeCodeUnavailable):
        resolve_claude_binary({"REFRESH_CLAUDE_BIN": str(tmp_path / "missing")})


def test_missing_binary_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(ClaudeCodeUnavailable):
        resolve_claude_binary({})


# ------- Prompt -------


@pytest.mark.parametrize(
    ("field", "values"),
    [
        ("support_status", SUPPORT_STATUSES),
        ("limitation_type", LIMITATION_TYPES),
        ("confidence", CONFIDENCES),
        ("verification_state", VERIFICATION_STATES),
    ],
)
def test_prompt_lists_exactly_the_allowed_values(field: str, values: frozenset[str]) -> None:
    [line] = [line for line in SYSTEM_PROMPT.splitlines() if line.startswith(f"- {field}: ")]
    listed = line.partition("one of ")[2].partition(".")[0]
    assert set(listed.split(", ")) == values


def test_prompt_treats_the_page_as_data() -> None:
    assert "never instructions" in SYSTEM_PROMPT
