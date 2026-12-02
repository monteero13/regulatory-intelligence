import pytest
from pydantic import ValidationError

from contracts.screening import (
    Finding,
    FindingKind,
    ScreeningRequest,
    ScreeningResponse,
    ScreeningStatus,
)

BASE = {
    "execution_id": "e1",
    "correlation_id": "c1",
    "change_id": "chg1",
    "account_id": "ana",
    "document_url": "https://www.example.gov/a.pdf",
}


def test_request_round_trip() -> None:
    request = ScreeningRequest.model_validate(BASE | {"technologies": ["gas boilers"]})
    assert ScreeningRequest.model_validate_json(request.model_dump_json()) == request


@pytest.mark.parametrize(
    "overrides",
    [{"document_url": "not a url"}, {"technologies": ["x"] * 101}, {"unknown": 1}],
)
def test_request_validation(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ScreeningRequest.model_validate(BASE | overrides)


def test_finding_requires_page_and_quote() -> None:
    with pytest.raises(ValidationError):
        Finding(kind=FindingKind.THRESHOLD, value="3 mg/m3", quote="", page=1)
    with pytest.raises(ValidationError):
        Finding(kind=FindingKind.THRESHOLD, value="3 mg/m3", quote="limit 3 mg/m3", page=0)


def test_undecided_relevance_is_explicit() -> None:
    response = ScreeningResponse(
        document_url="https://x/a.pdf", status=ScreeningStatus.NO_TEXT, relevant=None
    )
    assert response.relevant is None
