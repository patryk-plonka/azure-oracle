import subprocess
import tomllib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
QUALITY_WORKFLOW = ROOT / ".github" / "workflows" / "pr-quality.yml"
AI_WORKFLOW = ROOT / ".github" / "workflows" / "pr-ai-review.yml"
DEPLOY_WORKFLOW = ROOT / ".github" / "workflows" / "deploy-production.yml"
CHECKOUT_REF = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
SETUP_UV_REF = "astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9"
UPLOAD_ARTIFACT_REF = "actions/upload-artifact@65c4c4a1ddee5b72f698fdd19549f0f0fb45cf08"


def _workflow(path: Path = QUALITY_WORKFLOW) -> dict[str, Any]:
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    # PyYAML follows YAML 1.1 and parses the unquoted `on` key as True.
    if True in loaded:
        loaded["on"] = loaded.pop(True)
    return loaded


def _steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    steps = job.get("steps")
    assert isinstance(steps, list)
    return steps


def _runs(job: dict[str, Any]) -> list[str]:
    return [step["run"] for step in _steps(job) if "run" in step]


def _uses(job: dict[str, Any]) -> list[str]:
    return [step["uses"] for step in _steps(job) if "uses" in step]


def _is_ignored(path: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--quiet", path],
        cwd=ROOT,
        check=False,
    )
    return result.returncode == 0


def test_quality_workflow_event_permissions_and_runner() -> None:
    workflow = _workflow()

    assert workflow["on"] == {
        "pull_request": {"types": ["opened", "synchronize", "ready_for_review"]},
        "workflow_call": {},
    }
    assert workflow["permissions"] == {"contents": "read"}
    assert set(workflow["jobs"]) == {"lint", "audit", "typecheck", "tests"}
    assert all(job["runs-on"] == "ubuntu-24.04" for job in workflow["jobs"].values())
    # A release holds the production concurrency group while these jobs run.
    assert all(job["timeout-minutes"] == 15 for job in workflow["jobs"].values())


def test_quality_workflow_uses_immutable_actions_and_locked_python() -> None:
    workflow = _workflow()

    for job in workflow["jobs"].values():
        assert _uses(job) == [CHECKOUT_REF, SETUP_UV_REF]
        checkout = _steps(job)[0]
        assert checkout["with"] == {
            "ref": "${{ github.sha }}",
            "persist-credentials": False,
        }
        setup_uv = _steps(job)[1]
        assert setup_uv["with"] == {"version": "0.12.1"}
        assert "uv python install 3.12" in _runs(job)
        assert "uv sync --locked --group dev" in _runs(job)


def test_quality_workflow_runs_canonical_checks() -> None:
    jobs = _workflow()["jobs"]

    assert _runs(jobs["lint"])[-2:] == ["uv run ruff check .", "uv run ruff format --check ."]
    assert _runs(jobs["audit"])[-2:] == [
        (
            "uv export --locked --no-hashes --format requirements-txt --no-emit-project "
            '--output-file "$RUNNER_TEMP/requirements.txt"'
        ),
        'uv run pip-audit -r "$RUNNER_TEMP/requirements.txt" --disable-pip --no-deps',
    ]
    assert _runs(jobs["typecheck"])[-1] == "uv run mypy ."
    assert _runs(jobs["tests"])[-1] == (
        "uv run pytest tests/ -v --cov --cov-branch --cov-report=term-missing"
    )


def test_quality_workflow_uses_isolated_postgresql_without_provider_secrets() -> None:
    workflow = _workflow()
    test_job = workflow["jobs"]["tests"]
    postgres = test_job["services"]["postgres"]

    assert postgres["image"] == "postgres:16"
    assert "pg_isready" in postgres["options"]
    assert set(test_job["env"]) == {"TEST_DATABASE_URL"}
    assert "azlimits_test" in test_job["env"]["TEST_DATABASE_URL"]

    workflow_text = QUALITY_WORKFLOW.read_text(encoding="utf-8")
    assert "DATABASE_URL:" not in workflow_text.replace("TEST_DATABASE_URL:", "")
    assert "OPENROUTER" not in workflow_text
    assert "RAILWAY" not in workflow_text
    assert "secrets." not in workflow_text
    assert "pull_request_target" not in workflow_text


def test_only_required_github_and_concept_assets_are_trackable() -> None:
    trackable = [
        ".github/workflows/pr-quality.yml",
        ".github/workflows/pr-ai-review.yml",
        ".github/workflows/deploy-production.yml",
        ".github/pr-ai-review-rubric.md",
        "concept/azure_limitations_db.csv",
        # `railway up` honors .gitignore: ignoring this would deploy an `unknown` SHA.
        "release.json",
    ]
    ignored = [
        ".github/local-course-material.md",
        ".github/workflows/unplanned.yml",
        "concept/local-research.md",
        "concept/other.csv",
    ]

    assert all(not _is_ignored(path) for path in trackable)
    assert all(_is_ignored(path) for path in ignored)


def test_coverage_policy_measures_application_line_and_branch_coverage() -> None:
    configuration = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    coverage = configuration["tool"]["coverage"]

    assert coverage["run"]["branch"] is True
    assert coverage["run"]["source"] == ["."]
    assert coverage["run"]["omit"] == [
        "tests/*",
        "migrations/*",
        "azure_oracle.egg-info/*",
        ".venv/*",
    ]
    assert coverage["report"]["show_missing"] is True
    assert coverage["report"]["fail_under"] == 88


def test_ai_workflow_event_eligibility_permissions_and_runner() -> None:
    workflow = _workflow(AI_WORKFLOW)
    job = workflow["jobs"]["review"]

    assert workflow["on"] == {"pull_request_target": {"types": ["opened", "ready_for_review"]}}
    assert workflow["permissions"] == {
        "contents": "read",
        "pull-requests": "write",
    }
    assert set(workflow["jobs"]) == {"review"}
    assert job["runs-on"] == "ubuntu-24.04"
    assert job["if"] == (
        "github.event.repository.visibility == 'public' && "
        "github.event.pull_request.head.repo.full_name == github.repository && "
        "github.event.pull_request.draft == false"
    )


def test_ai_workflow_uses_trusted_base_checkout_and_pinned_tools() -> None:
    workflow = _workflow(AI_WORKFLOW)
    steps = _steps(workflow["jobs"]["review"])

    assert _uses(workflow["jobs"]["review"]) == [CHECKOUT_REF, SETUP_UV_REF]
    assert steps[0]["with"] == {
        "ref": "${{ github.event.pull_request.base.sha }}",
        "persist-credentials": False,
    }
    assert steps[1]["with"] == {"version": "0.12.1"}
    assert _runs(workflow["jobs"]["review"]) == [
        "uv python install 3.12",
        "uv sync --locked --group dev",
        "uv run python pr_review.py",
    ]


def test_ai_workflow_serializes_runs_by_pull_request() -> None:
    workflow = _workflow(AI_WORKFLOW)

    assert workflow["concurrency"] == {
        "group": "pr-ai-review-${{ github.event.pull_request.number }}",
        "cancel-in-progress": True,
    }


def test_ai_workflow_exposes_secrets_only_to_the_worker_step() -> None:
    workflow = _workflow(AI_WORKFLOW)
    steps = _steps(workflow["jobs"]["review"])
    worker = steps[-1]

    assert worker["run"] == "uv run python pr_review.py"
    assert worker["env"] == {
        "GITHUB_TOKEN": "${{ secrets.GITHUB_TOKEN }}",
        "OPENROUTER_MODEL": "${{ vars.OPENROUTER_MODEL }}",
        "OPENROUTER_API_KEY": "${{ secrets.OPENROUTER_API_KEY }}",
    }
    assert all("env" not in step for step in steps[:-1])


def test_ai_workflow_never_executes_pull_request_content() -> None:
    workflow = _workflow(AI_WORKFLOW)
    job = workflow["jobs"]["review"]
    workflow_text = AI_WORKFLOW.read_text(encoding="utf-8")
    run_text = "\n".join(_runs(job))

    assert "pull_request.head.sha" not in workflow_text
    assert "refs/pull" not in workflow_text
    assert "github.event.pull_request.head.ref" not in workflow_text
    assert "github.head_ref" not in workflow_text
    assert "pytest" not in run_text
    assert "ruff" not in run_text
    assert "mypy" not in run_text
    assert "git push" not in run_text
    assert "gh pr" not in run_text
    assert "${{" not in run_text
    assert "tools" not in workflow_text


def test_quality_and_ai_workflows_keep_separate_trust_profiles() -> None:
    quality_text = QUALITY_WORKFLOW.read_text(encoding="utf-8")
    ai_workflow = _workflow(AI_WORKFLOW)

    assert "pull_request_target" not in quality_text
    assert "OPENROUTER" not in quality_text
    assert "secrets." not in quality_text
    assert ai_workflow["permissions"] == {
        "contents": "read",
        "pull-requests": "write",
    }


def test_deploy_workflow_has_exact_trigger_permissions_and_serialization() -> None:
    workflow = _workflow(DEPLOY_WORKFLOW)

    assert workflow["on"] == {"push": {"branches": ["main"]}}
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["concurrency"] == {
        "group": "railway-production",
        "cancel-in-progress": False,
    }
    assert set(workflow["jobs"]) == {"quality", "deploy"}
    assert workflow["jobs"]["quality"] == {"uses": "./.github/workflows/pr-quality.yml"}
    deploy = workflow["jobs"]["deploy"]
    assert deploy["needs"] == "quality"
    assert deploy["environment"] == "production"
    assert deploy["runs-on"] == "ubuntu-24.04"


def test_deploy_workflow_checks_out_exact_sha_and_generates_metadata_first() -> None:
    steps = _steps(_workflow(DEPLOY_WORKFLOW)["jobs"]["deploy"])
    checkout = steps[0]
    metadata_index = next(
        index for index, step in enumerate(steps) if step.get("name") == "Generate release metadata"
    )
    deploy_index = next(
        index
        for index, step in enumerate(steps)
        if step.get("name") == "Deploy exact source to Railway"
    )

    assert checkout == {
        "uses": CHECKOUT_REF,
        "with": {"ref": "${{ github.sha }}", "persist-credentials": False},
    }
    assert metadata_index < deploy_index
    metadata = steps[metadata_index]
    assert metadata["env"] == {"EXPECTED_GIT_SHA": "${{ github.sha }}"}
    assert "release.json" in metadata["run"]
    assert "os.environ['EXPECTED_GIT_SHA']" in metadata["run"]
    assert "${{" not in metadata["run"]


def test_deploy_workflow_uses_only_immutable_actions() -> None:
    deploy = _workflow(DEPLOY_WORKFLOW)["jobs"]["deploy"]

    assert _uses(deploy) == [CHECKOUT_REF, SETUP_UV_REF, UPLOAD_ARTIFACT_REF]


def test_deploy_workflow_bounds_every_long_running_step() -> None:
    deploy = _workflow(DEPLOY_WORKFLOW)["jobs"]["deploy"]
    limits = {
        step["name"]: step["timeout-minutes"]
        for step in _steps(deploy)
        if "timeout-minutes" in step
    }

    assert limits == {
        "Deploy exact source to Railway": 20,
        "Correlate Railway deployment status": 5,
        "Verify runtime SHA and health": 5,
    }
    # Leaves room for setup and for the evidence steps after a timed-out upload.
    assert deploy["timeout-minutes"] == 40


def test_deploy_workflow_refuses_superseded_reruns_before_deploying() -> None:
    steps = _steps(_workflow(DEPLOY_WORKFLOW)["jobs"]["deploy"])
    names = [step.get("name") for step in steps]
    guard = steps[names.index("Refuse to re-run a superseded release")]

    assert names.index("Refuse to re-run a superseded release") < names.index(
        "Deploy exact source to Railway"
    )
    assert guard["if"] == "github.run_attempt > 1"
    assert guard["env"] == {
        "GH_TOKEN": "${{ github.token }}",
        "EXPECTED_GIT_SHA": "${{ github.sha }}",
    }
    assert "continue-on-error" not in guard
    assert "commits/main" in guard["run"]
    assert "exit 1" in guard["run"]
    assert "${{" not in guard["run"]
    # An `if:` here could let the upload run after the guard has failed.
    assert "if" not in steps[names.index("Deploy exact source to Railway")]


def test_deploy_workflow_pins_cli_and_targets_railway_explicitly() -> None:
    steps = _steps(_workflow(DEPLOY_WORKFLOW)["jobs"]["deploy"])
    install = next(step for step in steps if step.get("name") == "Install pinned Railway CLI")
    deploy = next(step for step in steps if step.get("name") == "Deploy exact source to Railway")
    status = next(
        step for step in steps if step.get("name") == "Correlate Railway deployment status"
    )

    assert "@railway/cli@5.30.1" in install["run"]
    assert '"railway 5.30.1"' in install["run"]
    assert "railway up --json" in deploy["run"]
    assert "--detach" not in deploy["run"]
    assert '--project "$RAILWAY_PROJECT_ID"' in deploy["run"]
    assert '--environment "$RAILWAY_ENVIRONMENT_ID"' in deploy["run"]
    assert '--service "$RAILWAY_SERVICE_ID"' in deploy["run"]
    assert '--message "$EXPECTED_GIT_SHA"' in deploy["run"]
    assert "railway deployment list --json" in status["run"]
    assert '--project "$RAILWAY_PROJECT_ID"' in status["run"]
    assert '--environment "$RAILWAY_ENVIRONMENT_ID"' in status["run"]
    assert '--service "$RAILWAY_SERVICE_ID"' in status["run"]


def test_deploy_workflow_scopes_token_to_railway_cli_steps_only() -> None:
    workflow = _workflow(DEPLOY_WORKFLOW)
    assert "env" not in workflow
    assert all("env" not in job for job in workflow["jobs"].values())
    steps = _steps(workflow["jobs"]["deploy"])
    token_steps = [step for step in steps if "RAILWAY_TOKEN" in step.get("env", {})]

    assert [step["name"] for step in token_steps] == [
        "Deploy exact source to Railway",
        "Correlate Railway deployment status",
    ]
    assert all(
        step["env"]["RAILWAY_TOKEN"] == "${{ secrets.RAILWAY_TOKEN }}" for step in token_steps
    )
    workflow_text = DEPLOY_WORKFLOW.read_text(encoding="utf-8")
    assert workflow_text.count("secrets.") == len(token_steps)
    for forbidden in [
        "DATABASE_URL",
        "GITHUB_OAUTH_CLIENT_SECRET",
        "TOKEN_HASH_SALT",
        "OPENROUTER",
        "RAILWAY_API_TOKEN",
        "Authorization:",
    ]:
        assert forbidden not in workflow_text


def test_deploy_workflow_runs_verifier_after_status_and_retains_safe_evidence() -> None:
    steps = _steps(_workflow(DEPLOY_WORKFLOW)["jobs"]["deploy"])
    status_index = next(
        index
        for index, step in enumerate(steps)
        if step.get("name") == "Correlate Railway deployment status"
    )
    verify_index = next(
        index
        for index, step in enumerate(steps)
        if step.get("name") == "Verify runtime SHA and health"
    )
    artifact = steps[-1]

    assert status_index < verify_index
    verify = steps[verify_index]
    assert verify["if"] == "always()"
    assert "continue-on-error" not in verify
    assert "verify_release.py" in verify["run"]
    assert '--expected-sha "$EXPECTED_GIT_SHA"' in verify["run"]
    assert '--base-url "$APPLICATION_URL"' in verify["run"]
    assert "--output release-evidence.json" in verify["run"]
    assert "RAILWAY_TOKEN" not in verify["env"]
    assert artifact["if"] == "always()"
    assert artifact["uses"] == UPLOAD_ARTIFACT_REF
    assert artifact["with"] == {
        "name": "production-release-evidence-${{ github.sha }}",
        "path": "release-evidence.json",
        "if-no-files-found": "error",
        "retention-days": 30,
    }
