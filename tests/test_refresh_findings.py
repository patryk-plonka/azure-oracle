"""Finding model strictness, field values and JSON schema. Needs no database."""

from typing import Any

import pytest
from pydantic import ValidationError

import seed
from refresh.findings import (
    CONFIDENCES,
    LIMITATION_TYPES,
    SUPPORT_STATUSES,
    VERIFICATION_STATES,
    Finding,
    finding_json_schema,
)
from tests.refresh_fakes import QUOTE, finding_payload

PROVENANCE = ("source_url", "quote", "confidence", "verification_state")
CAPPED = ("service", "environment", "region", "sku_tier", "auth_mode", "network_mode")
OPTIONAL = (
    "feature",
    "condition",
    "details",
    "environment",
    "region",
    "sku_tier",
    "auth_mode",
    "network_mode",
    "workaround",
)


def _error_fields(payload: dict[str, Any]) -> list[Any]:
    with pytest.raises(ValidationError) as raised:
        Finding.model_validate(payload)
    return [error["loc"] for error in raised.value.errors()]


@pytest.mark.parametrize(
    ("values", "key"),
    [
        (SUPPORT_STATUSES, "support_status"),
        (LIMITATION_TYPES, "limitation_type"),
        (CONFIDENCES, "confidence"),
    ],
)
def test_field_values_match_the_existing_dataset(values: frozenset[str], key: str) -> None:
    assert values == seed.SUPPORTED_VALUES[key]


def test_valid_finding_is_kept_as_returned() -> None:
    payload = finding_payload(region="West Europe", workaround=None)
    finding = Finding.model_validate(payload)
    assert finding.model_dump(exclude_unset=True) == payload
    assert all(getattr(finding, name) is None for name in OPTIONAL if name not in payload)


def test_free_text_is_stripped() -> None:
    finding = Finding.model_validate(
        finding_payload(service=" Azure Firewall\n", quote=f" {QUOTE}")
    )
    assert (finding.service, finding.quote) == ("Azure Firewall", QUOTE)


@pytest.mark.parametrize("field", [*PROVENANCE, "service", "support_status", "limitation_type"])
@pytest.mark.parametrize("value", ["", " \n\t", None])
def test_blank_or_null_required_field_is_rejected(field: str, value: str | None) -> None:
    assert _error_fields(finding_payload(**{field: value})) == [(field,)]


@pytest.mark.parametrize("field", [*PROVENANCE, "service", "support_status", "limitation_type"])
def test_absent_required_field_is_rejected(field: str) -> None:
    payload = finding_payload()
    del payload[field]
    assert _error_fields(payload) == [(field,)]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("support_status", "broken"),
        ("limitation_type", "quota"),
        ("confidence", "low"),
        ("confidence", "High"),
        ("verification_state", "approved"),
    ],
)
def test_unknown_field_value_is_rejected(field: str, value: str) -> None:
    assert _error_fields(finding_payload(**{field: value})) == [(field,)]


def test_extra_key_is_rejected() -> None:
    assert _error_fields(finding_payload(severity="high")) == [("severity",)]


@pytest.mark.parametrize("field", CAPPED)
def test_column_length_is_enforced(field: str) -> None:
    Finding.model_validate(finding_payload(**{field: "x" * 255}))
    assert _error_fields(finding_payload(**{field: "x" * 256})) == [(field,)]


@pytest.mark.parametrize(("field", "value"), [("quote", 42), ("region", 7), ("feature", ["x"])])
def test_wrong_type_is_rejected_not_coerced(field: str, value: object) -> None:
    assert _error_fields(finding_payload(**{field: value})) == [(field,)]


def test_finding_is_immutable() -> None:
    finding = Finding.model_validate(finding_payload())
    with pytest.raises(ValidationError):
        finding.quote = "Something else entirely."  # type: ignore[misc]


def test_json_schema_requires_provenance_and_lists_the_allowed_values() -> None:
    schema: Any = finding_json_schema()
    assert schema["required"] == ["findings"]
    item = schema["properties"]["findings"]["items"]
    assert set(PROVENANCE) <= set(item["required"])
    assert not set(OPTIONAL) & set(item["required"])
    assert item["additionalProperties"] is False
    for field, values in {
        "support_status": SUPPORT_STATUSES,
        "limitation_type": LIMITATION_TYPES,
        "confidence": CONFIDENCES,
        "verification_state": VERIFICATION_STATES,
    }.items():
        assert set(item["properties"][field]["enum"]) == values
