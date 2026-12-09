"""Migration round trip for the refresh_sources table (needs TEST_DATABASE_URL)."""

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect

PREVIOUS_REVISION = "20261207_01"
CHECK_CONSTRAINTS = {
    "ck_refresh_sources_title_not_blank",
    "ck_refresh_sources_source_type_allowed",
    "ck_refresh_sources_origin_allowed",
}


def _alembic(engine: Engine, action: str, revision: str) -> None:
    config = Config("alembic.ini")
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        getattr(command, action)(config, revision)


def test_refresh_sources_migration_round_trip(test_engine: Engine) -> None:
    _alembic(test_engine, "upgrade", "head")
    try:
        inspector = inspect(test_engine)
        assert "refresh_sources" in inspector.get_table_names()
        uniques = {c["name"] for c in inspector.get_unique_constraints("refresh_sources")}
        assert "uq_refresh_sources_url" in uniques
        checks = {c["name"] for c in inspector.get_check_constraints("refresh_sources")}
        assert CHECK_CONSTRAINTS <= checks

        _alembic(test_engine, "downgrade", PREVIOUS_REVISION)
        tables = inspect(test_engine).get_table_names()
        assert "refresh_sources" not in tables
        assert "refresh_runs" in tables
    finally:
        # Never leave the shared session-scoped database without refresh_sources.
        _alembic(test_engine, "upgrade", "head")
    assert "refresh_sources" in inspect(test_engine).get_table_names()
