"""Document screening HTTP contract v1: orchestrator -> documents (ADR 0002, ADR 0010).

POST /v1/screenings, one document per request. Large data stays in storage (references only).
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

MAX_CONTEXT_TERMS = 100  # v1.1: raised from 50 (backwards compatible)
MAX_FINDINGS = 30
MAX_QUOTE_CHARS = 500


class ScreeningRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    execution_id: str = Field(min_length=1, max_length=128)
    correlation_id: str = Field(min_length=1, max_length=128)
    change_id: str = Field(min_length=1, max_length=128)
    account_id: str = Field(min_length=1, max_length=128)
    document_url: HttpUrl
    technologies: list[str] = Field(default=[], max_length=MAX_CONTEXT_TERMS)
    parameters: list[str] = Field(default=[], max_length=MAX_CONTEXT_TERMS)


class ScreeningStatus(StrEnum):
    SCREENED = "SCREENED"  # relevance decided (True/False) or flagged for review (None)
    UNSUPPORTED = "UNSUPPORTED"  # not a PDF, encrypted, too large, too many pages
    NO_TEXT = "NO_TEXT"  # no extractable text (scanned; OCR is post-MVP)
    FAILED = "FAILED"  # download or processing error


class FindingKind(StrEnum):
    TECHNOLOGY = "TECHNOLOGY"
    PARAMETER = "PARAMETER"
    REQUIREMENT = "REQUIREMENT"
    DATE = "DATE"
    THRESHOLD = "THRESHOLD"
    REFERENCE = "REFERENCE"


class Finding(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: FindingKind
    value: str = Field(min_length=1, max_length=300)
    quote: str = Field(min_length=1, max_length=MAX_QUOTE_CHARS, description="Verbatim excerpt")
    page: int = Field(ge=1)


class ScreeningResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    document_url: str
    status: ScreeningStatus
    relevant: bool | None = Field(description="None = undecided: needs human review")
    explanation: str = ""
    findings: list[Finding] = Field(default=[], max_length=MAX_FINDINGS)
    document_sha256: str | None = None
    storage_ref: str | None = None
    page_count: int | None = None
    pages_screened: list[int] = []
    coverage_complete: bool = False
    screening_id: str | None = None
    reused: bool = Field(default=False, description="Result reused for an identical document")
    classifier: str | None = None
    prompt_version: str | None = None
    error: str | None = None
    # Added in v1.1 (optional, backwards compatible): "fast" or "agent" (ADR 0013).
    method: str | None = None
