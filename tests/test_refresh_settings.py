from datetime import timedelta

import pytest

from refresh.settings import (
    DEFAULT_MIN_INTERVAL,
    MIN_INTERVAL_ENV,
    RefreshConfigError,
    resolve_min_interval,
)


def test_default_is_24_hours() -> None:
    assert resolve_min_interval(None, {}) == DEFAULT_MIN_INTERVAL == timedelta(hours=24)


def test_blank_env_falls_back_to_default() -> None:
    assert resolve_min_interval(None, {MIN_INTERVAL_ENV: "  "}) == DEFAULT_MIN_INTERVAL


def test_env_overrides_default() -> None:
    assert resolve_min_interval(None, {MIN_INTERVAL_ENV: "1.5"}) == timedelta(hours=1.5)


def test_cli_overrides_env() -> None:
    assert resolve_min_interval(2.0, {MIN_INTERVAL_ENV: "48"}) == timedelta(hours=2)


def test_zero_disables_guard() -> None:
    assert resolve_min_interval(0.0, {}) == timedelta(0)


def test_upper_bound_is_accepted() -> None:
    assert resolve_min_interval(8760.0, {}) == timedelta(hours=8760)


@pytest.mark.parametrize("value", [-1.0, float("nan"), float("inf"), 8760.5])
def test_invalid_cli_values_are_rejected(value: float) -> None:
    with pytest.raises(RefreshConfigError, match="--min-interval-hours"):
        resolve_min_interval(value, {})


@pytest.mark.parametrize("value", ["abc", "-2", "nan", "inf", "100000"])
def test_invalid_env_values_are_rejected_without_echoing_other_env(value: str) -> None:
    env = {MIN_INTERVAL_ENV: value, "DATABASE_URL": "postgresql://u:s3cret@h/db"}
    with pytest.raises(RefreshConfigError, match=MIN_INTERVAL_ENV) as caught:
        resolve_min_interval(None, env)
    assert "s3cret" not in str(caught.value)
