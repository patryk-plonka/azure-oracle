"""Migration, drift and CI wiring checks for the refresh_runs table."""

import ast
from pathlib import Path
from typing import Any, cast

import yaml
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Engine, inspect

from models import Base
from refresh.models import RefreshBase

REPO_ROOT = Path(__file__).resolve().parent.parent
PREVIOUS_REVISION = "20260807_01"


def _alembic(engine: Engine, action: str, revision: str) -> None:
    config = Config("alembic.ini")
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        getattr(command, action)(config, revision)


def _mentions_refresh_runs(entry: Any) -> bool:
    if isinstance(entry, list):
        return any(_mentions_refresh_runs(item) for item in entry)
    return "refresh_runs" in repr(entry)


def test_refresh_runs_migration_round_trip(test_engine: Engine) -> None:
    _alembic(test_engine, "upgrade", "head")
    try:
        inspector = inspect(test_engine)
        assert "refresh_runs" in inspector.get_table_names()
        checks = {c["name"] for c in inspector.get_check_constraints("refresh_runs")}
        assert "ck_refresh_runs_status_allowed" in checks
        indexes = {i["name"] for i in inspector.get_indexes("refresh_runs")}
        assert "ix_refresh_runs_started_at" in indexes

        _alembic(test_engine, "downgrade", PREVIOUS_REVISION)
        assert "refresh_runs" not in inspect(test_engine).get_table_names()
    finally:
        # Never leave the shared session-scoped database without refresh_runs.
        _alembic(test_engine, "upgrade", "head")
    assert "refresh_runs" in inspect(test_engine).get_table_names()


def _autogenerate_diff(engine: Engine) -> list[Any]:
    _alembic(engine, "upgrade", "head")
    # Same metadata list env.py targets; alembic accepts a sequence at runtime,
    # but its stub types the argument as a single MetaData.
    metadata = cast(Any, [Base.metadata, RefreshBase.metadata])
    with engine.connect() as connection:
        return list(compare_metadata(MigrationContext.configure(connection), metadata))


def test_refresh_runs_has_no_autogenerate_drift(test_engine: Engine) -> None:
    diff = _autogenerate_diff(test_engine)
    assert [entry for entry in diff if _mentions_refresh_runs(entry)] == []


def test_full_metadata_has_no_autogenerate_drift(test_engine: Engine) -> None:
    # Includes uq_licenses_active_user, now declared on License.
    assert _autogenerate_diff(test_engine) == []


def test_env_py_targets_refresh_metadata() -> None:
    tree = ast.parse((REPO_ROOT / "migrations" / "env.py").read_text(encoding="utf-8"))
    targets = [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "target_metadata" for t in node.targets)
    ]
    assert len(targets) == 1
    value = targets[0]
    assert isinstance(value, ast.List)
    rendered = {ast.unparse(element) for element in value.elts}
    assert {"Base.metadata", "RefreshBase.metadata"} <= rendered


def test_pr_quality_tests_job_runs_alembic_check() -> None:
    workflow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "pr-quality.yml").read_text(encoding="utf-8")
    )
    steps = workflow["jobs"]["tests"]["steps"]
    check_steps = [step for step in steps if "alembic check" in str(step.get("run", ""))]
    assert len(check_steps) == 1
    step = check_steps[0]
    assert "alembic upgrade head" in step["run"]
    # DATABASE_URL comes inline from the isolated service URL; a `DATABASE_URL:`
    # key is forbidden by test_pr_workflows (no provider database in CI).
    assert step["run"].count('DATABASE_URL="$TEST_DATABASE_URL"') == 2
    assert "env" not in step
    assert step["if"] == "github.event_name == 'pull_request'"

    runs = [str(s.get("run", "")) for s in steps]
    check_index = runs.index(step["run"])
    sync_index = next(i for i, r in enumerate(runs) if "uv sync" in r)
    pytest_index = next(i for i, r in enumerate(runs) if "pytest" in r)
    assert sync_index < check_index < pytest_index
