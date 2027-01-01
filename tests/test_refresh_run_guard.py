from datetime import UTC, datetime, timedelta

import pytest

from refresh.run_guard import evaluate_guard

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
DAY = timedelta(hours=24)


def test_no_last_run_is_allowed() -> None:
    decision = evaluate_guard(None, NOW, DAY)
    assert decision.allowed
    assert decision.last_started_at is None
    assert decision.next_allowed_at is None


def test_inside_interval_is_denied_with_next_allowed_time() -> None:
    last = NOW - timedelta(hours=1)
    decision = evaluate_guard(last, NOW, DAY)
    assert not decision.allowed
    assert decision.last_started_at == last
    assert decision.next_allowed_at == last + DAY


def test_exactly_at_boundary_is_allowed() -> None:
    assert evaluate_guard(NOW - DAY, NOW, DAY).allowed


def test_after_interval_is_allowed() -> None:
    assert evaluate_guard(NOW - timedelta(hours=25), NOW, DAY).allowed


def test_zero_interval_is_always_allowed() -> None:
    assert evaluate_guard(NOW, NOW, timedelta(0)).allowed


@pytest.mark.parametrize(
    ("last", "now"),
    [
        (None, NOW.replace(tzinfo=None)),
        ((NOW - timedelta(hours=1)).replace(tzinfo=None), NOW),
    ],
)
def test_naive_datetimes_are_rejected(last: datetime | None, now: datetime) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        evaluate_guard(last, now, DAY)
