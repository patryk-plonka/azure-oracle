"""Static module boundary for the refresh workflow (AGENTS.md, "Refresh Workflow").

Walks the imports of every ``refresh/**/*.py`` file with ``ast``. Needs no database.
"""

import ast
import sys
from pathlib import Path

import pytest

from refresh.models import RefreshBase

REPO_ROOT = Path(__file__).resolve().parent.parent
REFRESH_FILES = sorted((REPO_ROOT / "refresh").rglob("*.py"))

FORBIDDEN_MODULES = {"main", "auth", "mcp_server", "query", "logging_middleware", "seed"}
FORBIDDEN_PREFIXES = ("fastapi", "starlette")
ALLOWED_FIRST_PARTY = {"models", "database", "schemas", "refresh"}
ALLOWED_MODELS_NAMES = {"Source", "Limitation"}
FIRST_PARTY = {path.stem for path in REPO_ROOT.glob("*.py")} | {"refresh", "migrations", "tests"}


def _imports(path: Path) -> list[tuple[str, list[str]]]:
    """Return (top-level module, imported names) for each absolute import."""
    found: list[tuple[str, list[str]]] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            found.extend((alias.name, []) for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.append((node.module, [alias.name for alias in node.names]))
    return found


def _violations(path: Path) -> list[str]:
    problems: list[str] = []
    for module, names in _imports(path):
        top = module.split(".")[0]
        if top in FORBIDDEN_MODULES or top.startswith(FORBIDDEN_PREFIXES):
            problems.append(f"imports forbidden module {module}")
        elif top in FIRST_PARTY and top not in ALLOWED_FIRST_PARTY:
            problems.append(f"imports first-party module {module} outside the allowlist")
        if module == "models" and set(names) - ALLOWED_MODELS_NAMES:
            problems.append(f"imports {sorted(set(names) - ALLOWED_MODELS_NAMES)} from models")
        if module == "models" and not names:
            problems.append("imports the whole models module")
    return problems


def test_refresh_package_has_modules() -> None:
    assert REFRESH_FILES, "refresh/ package not found"


@pytest.mark.parametrize("path", REFRESH_FILES, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_refresh_module_respects_import_boundary(path: Path) -> None:
    assert _violations(path) == []


def test_boundary_checker_catches_forbidden_imports(tmp_path: Path) -> None:
    bad = tmp_path / "bad.py"
    bad.write_text(
        "import main\n"
        "from fastapi import Depends\n"
        "from models import User, Source\n"
        "import onboarding_cli\n"
        "import models\n",
        encoding="utf-8",
    )
    problems = _violations(bad)
    assert any("main" in p for p in problems)
    assert any("fastapi" in p for p in problems)
    assert any("User" in p for p in problems)
    assert any("onboarding_cli" in p for p in problems)
    assert any("whole models module" in p for p in problems)


def test_boundary_checker_allows_whitelisted_imports(tmp_path: Path) -> None:
    good = tmp_path / "good.py"
    good.write_text(
        "import json\n"
        "from models import Source, Limitation\n"
        "from database import create_session_factory\n"
        "from refresh.models import RefreshRun\n"
        "from . import settings\n",
        encoding="utf-8",
    )
    assert _violations(good) == []


def test_refresh_metadata_owns_only_refresh_tables() -> None:
    assert set(RefreshBase.metadata.tables.keys()) == {"refresh_runs", "refresh_sources"}


def test_stdlib_is_not_treated_as_first_party() -> None:
    assert not (FIRST_PARTY & set(sys.stdlib_module_names))
