import pytest
from pydantic import ValidationError

from contracts.investigation import (
    MAX_RESOURCES,
    InvestigationRequest,
    InvestigationResponse,
    InvestigationStatus,
)

BASE = {
    "execution_id": "e1",
    "correlation_id": "c1",
    "change_id": "chg1",
    "account_id": "ana",
    "source_url": "https://www.example.gov/x",
}


def test_request_defaults_to_mvp_limits() -> None:
    request = InvestigationRequest.model_validate(BASE)
    assert request.max_depth == 3
    assert request.max_resources == 10


@pytest.mark.parametrize("overrides", [{"max_depth": 4}, {"max_resources": 11}, {"x": 1}])
def test_request_rejects_limits_above_policy_and_unknown_fields(overrides: dict[str, int]) -> None:
    with pytest.raises(ValidationError):
        InvestigationRequest.model_validate(BASE | overrides)


def test_request_bounds_hints() -> None:
    with pytest.raises(ValidationError):
        InvestigationRequest.model_validate(BASE | {"hints": ["x" * 501]})
    with pytest.raises(ValidationError):
        InvestigationRequest.model_validate(BASE | {"hints": ["x"] * 21})


def test_response_bounds_documents() -> None:
    with pytest.raises(ValidationError):
        InvestigationResponse(
            execution_id="e1",
            status=InvestigationStatus.COMPLETED,
            document_refs=[f"https://x/{i}.pdf" for i in range(MAX_RESOURCES + 1)],
        )


def test_v1_0_response_without_tooling_still_parses() -> None:
    from pathlib import Path

    raw = (Path(__file__).parent / "fixtures" / "investigation_response_v1_0.json").read_text()
    response = InvestigationResponse.model_validate_json(raw)
    assert response.tooling is None and response.investigation_id is None
    assert response.document_refs == ["https://www.example.gov/docs/a.pdf"]
    assert response.detail_document_refs == []  # v1.2 field defaults for v1.0 producers
