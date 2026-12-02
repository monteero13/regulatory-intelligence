import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from contracts import ClassificationStatus, EventEnvelope

FIXTURES = Path(__file__).parent / "fixtures"


class ChangeRef(BaseModel):
    change_id: str


def _valid(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "event_type": "change.normalized",
        "event_version": 1,
        "execution_id": "exec-1",
        "correlation_id": "corr-1",
        "account_id": "acc-1",
        "payload": {"change_id": "chg-1"},
    }
    return data | overrides


def test_round_trip() -> None:
    event = EventEnvelope[ChangeRef].model_validate(_valid())
    restored = EventEnvelope[ChangeRef].model_validate_json(event.model_dump_json())
    assert restored == event
    assert restored.payload.change_id == "chg-1"


def test_v1_fixture_still_parses() -> None:
    raw = json.loads((FIXTURES / "envelope_v1.json").read_text())
    event = EventEnvelope[ChangeRef].model_validate(raw)
    assert event.event_version == 1
    assert event.occurred_at == datetime(2026, 12, 2, 10, 15, tzinfo=UTC)


@pytest.mark.parametrize("field", ["event_type", "event_version", "execution_id", "account_id"])
def test_missing_required_field_rejected(field: str) -> None:
    data = _valid()
    del data[field]
    with pytest.raises(ValidationError):
        EventEnvelope[ChangeRef].model_validate(data)


def test_extra_field_rejected() -> None:
    with pytest.raises(ValidationError):
        EventEnvelope[ChangeRef].model_validate(_valid(unexpected="x"))


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValidationError):
        EventEnvelope[ChangeRef].model_validate(_valid(occurred_at="2026-12-02T10:15:00"))


def test_aware_datetime_normalized_to_utc() -> None:
    cet = timezone(timedelta(hours=1))
    event = EventEnvelope[ChangeRef].model_validate(
        _valid(occurred_at=datetime(2026, 12, 2, 11, 0, tzinfo=cet))
    )
    assert event.occurred_at.tzinfo == UTC
    assert event.occurred_at.hour == 10


@pytest.mark.parametrize("event_type", ["Change.Normalized", "change", "change..x", ""])
def test_invalid_event_type_rejected(event_type: str) -> None:
    with pytest.raises(ValidationError):
        EventEnvelope[ChangeRef].model_validate(_valid(event_type=event_type))


def test_event_version_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        EventEnvelope[ChangeRef].model_validate(_valid(event_version=0))


def test_envelope_is_immutable() -> None:
    event = EventEnvelope[ChangeRef].model_validate(_valid())
    with pytest.raises(ValidationError):
        event.account_id = "other"  # type: ignore[misc]


def test_classification_statuses() -> None:
    assert {s.value for s in ClassificationStatus} == {
        "RELEVANT",
        "NOT_RELEVANT",
        "AMBIGUOUS",
        "TECHNICAL_NOISE",
        "PENDING_REVIEW",
        "ERROR",
    }
