import os
import subprocess
import sys
from pathlib import Path

import database

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_api_modules_import_without_database_url() -> None:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"DATABASE_URL", "TEST_DATABASE_URL"}
    }
    env.update(
        {
            "APP_URL": "http://localhost",
            "GITHUB_OAUTH_CLIENT_ID": "test-client-id",
            "GITHUB_OAUTH_CLIENT_SECRET": "test-client-secret",
            "TOKEN_HASH_SALT": "test-token-hash-salt",
        }
    )

    result = subprocess.run(
        [sys.executable, "-c", "import auth, main"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_session_factory_is_created_once() -> None:
    assert database.get_session_factory() is database.get_session_factory()
