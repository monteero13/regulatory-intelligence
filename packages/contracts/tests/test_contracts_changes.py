import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from contracts import CHANGE_NORMALIZED, ChangeNormalizedV1, EventEnvelope

FIXTURE = Path(__file__).parent / "fixtures" / "change_normalized_v1.json"


def _raw() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text())
    return data


def test_v1_fixture_parses() -> None:
    event = EventEnvelope[ChangeNormalizedV1].model_validate(_raw())
    assert event.event_type == CHANGE_NORMALIZED
    assert event.payload.pagecrawl_check_id == 98765


def test_round_trip() -> None:
    event = EventEnvelope[ChangeNormalizedV1].model_validate(_raw())
    restored = EventEnvelope[ChangeNormalizedV1].model_validate_json(event.model_dump_json())
    assert restored == event


def test_payload_rejects_unknown_fields() -> None:
    raw = _raw()
    raw["payload"]["diff"] = "large content must not travel in events"
    with pytest.raises(ValidationError):
        EventEnvelope[ChangeNormalizedV1].model_validate(raw)


@pytest.mark.parametrize("field", ["change_id", "source_url", "detected_at", "pagecrawl_check_id"])
def test_payload_requires_field(field: str) -> None:
    raw = _raw()
    del raw["payload"][field]
    with pytest.raises(ValidationError):
        EventEnvelope[ChangeNormalizedV1].model_validate(raw)


def test_payload_rejects_invalid_url() -> None:
    raw = _raw()
    raw["payload"]["source_url"] = "not a url"
    with pytest.raises(ValidationError):
        EventEnvelope[ChangeNormalizedV1].model_validate(raw)
