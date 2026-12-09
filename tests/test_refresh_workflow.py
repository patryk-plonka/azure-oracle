"""run_refresh lifecycle against PostgreSQL (needs TEST_DATABASE_URL)."""

import json
import re
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from refresh.models import RefreshRun
from refresh.runs import ABANDONED_RUN_ERROR, finish_run
from refresh.settings import LlmBackend, RunSettings
from refresh.summary import RunSummary
from refresh.workflow import RunOutcome, run_refresh

T0 = datetime(2026, 12, 7, 8, 0, tzinfo=UTC)
DAY = timedelta(hours=24)
SETTINGS = RunSettings(llm_backend=LlmBackend.CLAUDE_CODE, min_interval=DAY)
FORBIDDEN_TABLES = (
    "users",
    "licenses",
    "tokens",
    "lifecycle_events",
    "auth_grants",
    "oauth_states",
)


@pytest.fixture
def session_factory(clean_test_database: Engine) -> Callable[[], Session]:
    return sessionmaker(bind=clean_test_database, expire_on_commit=False)


def _at(moment: datetime) -> Callable[[], datetime]:
    return lambda: moment


def _run(
    factory: Callable[[], Session],
    moment: datetime,
    settings: RunSettings = SETTINGS,
    **kwargs: Any,
) -> RunOutcome:
    return run_refresh(factory, settings, clock=_at(moment), **kwargs)


def _rows(factory: Callable[[], Session]) -> list[RefreshRun]:
    with factory() as session:
        return list(session.scalars(select(RefreshRun).order_by(RefreshRun.started_at)).all())


def _row(factory: Callable[[], Session], run_id: UUID) -> RefreshRun:
    with factory() as session:
        row = session.get(RefreshRun, run_id)
    assert row is not None
    return row


def _insert_running(factory: Callable[[], Session], started_at: datetime) -> UUID:
    run_id = uuid4()
    with factory() as session, session.begin():
        session.add(
            RefreshRun(
                id=run_id,
                started_at=started_at,
                status="running",
                llm_backend="claude-code",
                min_interval_seconds=int(DAY.total_seconds()),
            )
        )
    return run_id


def test_first_run_completes_and_records_empty_summary(
    session_factory: Callable[[], Session],
) -> None:
    outcome = _run(session_factory, T0)

    assert outcome.kind == "completed"
    assert outcome.summary == RunSummary.empty()
    assert outcome.abandoned_run_ids == ()
    rows = _rows(session_factory)
    assert len(rows) == 1
    row = rows[0]
    assert row.id == outcome.run_id
    assert row.status == "succeeded"
    assert row.started_at == T0
    assert row.finished_at == T0
    assert row.llm_backend == "claude-code"
    assert row.min_interval_seconds == 86400
    assert row.error_type is None
    assert row.summary_json is not None
    assert RunSummary.model_validate_json(row.summary_json) == RunSummary.empty()


def test_run_inside_interval_is_skipped_and_recorded(
    session_factory: Callable[[], Session],
) -> None:
    _run(session_factory, T0)
    outcome = _run(session_factory, T0 + timedelta(hours=1))

    assert outcome.kind == "skipped"
    assert outcome.summary is None
    assert outcome.decision.last_started_at == T0
    assert outcome.decision.next_allowed_at == T0 + DAY
    skipped = _row(session_factory, outcome.run_id)
    assert skipped.status == "skipped"
    assert skipped.finished_at == T0 + timedelta(hours=1)


def test_run_after_interval_completes(session_factory: Callable[[], Session]) -> None:
    _run(session_factory, T0)
    assert _run(session_factory, T0 + timedelta(hours=25)).kind == "completed"


def test_skipped_attempts_do_not_move_the_window(session_factory: Callable[[], Session]) -> None:
    _run(session_factory, T0)
    first = _run(session_factory, T0 + timedelta(hours=1))
    second = _run(session_factory, T0 + timedelta(hours=2))

    assert first.kind == second.kind == "skipped"
    assert first.decision.next_allowed_at == second.decision.next_allowed_at == T0 + DAY
    assert _run(session_factory, T0 + DAY).kind == "completed"


def test_body_exception_is_recorded_by_class_name_only(
    session_factory: Callable[[], Session],
) -> None:
    def failing_body(settings: RunSettings) -> RunSummary:
        raise RuntimeError("secret-ish detail")

    outcome = _run(session_factory, T0, body=failing_body)

    assert outcome.kind == "failed"
    assert outcome.error_type == "RuntimeError"
    row = _row(session_factory, outcome.run_id)
    assert row.status == "failed"
    assert row.error_type == "RuntimeError"
    assert row.finished_at == T0
    stored = " ".join(str(getattr(row, c.key)) for c in RefreshRun.__table__.columns)
    assert "secret-ish" not in stored
    # A failed run never counts: the next run is allowed immediately.
    assert _run(session_factory, T0 + timedelta(minutes=1)).kind == "completed"


def test_young_running_row_blocks_and_is_left_alone(
    session_factory: Callable[[], Session],
) -> None:
    running_id = _insert_running(session_factory, T0 - timedelta(hours=1))

    outcome = _run(session_factory, T0)

    assert outcome.kind == "skipped"
    assert outcome.abandoned_run_ids == ()
    assert _row(session_factory, running_id).status == "running"


def test_stale_running_row_is_marked_abandoned_once(
    session_factory: Callable[[], Session],
) -> None:
    stale_id = _insert_running(session_factory, T0 - timedelta(hours=7))

    outcome = _run(session_factory, T0)

    assert outcome.kind == "completed"
    assert outcome.abandoned_run_ids == (stale_id,)
    stale = _row(session_factory, stale_id)
    assert stale.status == "failed"
    assert stale.error_type == ABANDONED_RUN_ERROR
    assert stale.finished_at == T0

    later = _run(session_factory, T0 + timedelta(hours=1))
    assert later.kind == "skipped"
    assert later.abandoned_run_ids == ()


def test_finish_run_overwrites_abandoned_marker(session_factory: Callable[[], Session]) -> None:
    stale_id = _insert_running(session_factory, T0 - timedelta(hours=7))
    _run(session_factory, T0)
    assert _row(session_factory, stale_id).error_type == ABANDONED_RUN_ERROR

    with session_factory() as session:
        finish_run(session, stale_id, RunSummary(added=2), T0 + timedelta(minutes=5))

    row = _row(session_factory, stale_id)
    assert row.status == "succeeded"
    assert row.error_type is None
    assert row.finished_at == T0 + timedelta(minutes=5)
    assert row.summary_json is not None
    assert json.loads(row.summary_json)["added"] == 2


def test_keyboard_interrupt_is_recorded_and_reraised(
    session_factory: Callable[[], Session],
) -> None:
    def interrupted_body(settings: RunSettings) -> RunSummary:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        _run(session_factory, T0, body=interrupted_body)

    rows = _rows(session_factory)
    assert [(r.status, r.error_type) for r in rows] == [("failed", "KeyboardInterrupt")]
    assert _run(session_factory, T0 + timedelta(minutes=1)).kind == "completed"


def _factory_failing_after(
    factory: Callable[[], Session], healthy_calls: int
) -> Callable[[], Session]:
    calls = {"n": 0}

    def flaky() -> Session:
        calls["n"] += 1
        if calls["n"] > healthy_calls:
            raise OperationalError("UPDATE refresh_runs", {}, Exception("connection lost"))
        return factory()

    return flaky


def test_interrupt_survives_database_error_while_recording(
    session_factory: Callable[[], Session],
) -> None:
    def interrupted_body(settings: RunSettings) -> RunSummary:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        _run(_factory_failing_after(session_factory, 1), T0, body=interrupted_body)

    assert [r.status for r in _rows(session_factory)] == ["running"]


def test_database_error_while_recording_body_exception_propagates(
    session_factory: Callable[[], Session],
) -> None:
    def failing_body(settings: RunSettings) -> RunSummary:
        raise RuntimeError("boom")

    with pytest.raises(OperationalError):
        _run(_factory_failing_after(session_factory, 1), T0, body=failing_body)


def test_zero_interval_always_runs(session_factory: Callable[[], Session]) -> None:
    settings = RunSettings(llm_backend=LlmBackend.CLAUDE_CODE, min_interval=timedelta(0))
    outcomes = [_run(session_factory, T0, settings) for _ in range(3)]
    assert [o.kind for o in outcomes] == ["completed"] * 3
    assert all(r.min_interval_seconds == 0 for r in _rows(session_factory))


@pytest.fixture
def captured_sql(clean_test_database: Engine) -> Iterator[list[str]]:
    statements: list[str] = []

    def capture(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        statements.append(statement)

    event.listen(clean_test_database, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(clean_test_database, "before_cursor_execute", capture)


WRITE_TARGET = re.compile(
    r"^\s*(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+\"?(\w+)", re.IGNORECASE | re.MULTILINE
)


def test_runtime_write_boundary_touches_only_refresh_runs(
    session_factory: Callable[[], Session], captured_sql: list[str]
) -> None:
    assert _run(session_factory, T0).kind == "completed"
    assert _run(session_factory, T0 + timedelta(hours=1)).kind == "skipped"

    assert captured_sql, "no SQL captured"
    for statement in captured_sql:
        lowered = statement.lower()
        for table in FORBIDDEN_TABLES:
            assert not re.search(rf"\b{table}\b", lowered), (table, statement)
    written = {match.lower() for s in captured_sql for match in WRITE_TARGET.findall(s)}
    assert written == {"refresh_runs"}
