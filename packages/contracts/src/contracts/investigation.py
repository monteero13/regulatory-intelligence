"""Browser investigation HTTP contract v1: orchestrator -> browser (ADR 0002, ADR 0009).

POST /v1/investigations. Large artifacts travel as storage references; text is bounded.
"""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from contracts.events import UtcDatetime

MAX_DEPTH = 3  # CLAUDE.md §6
MAX_RESOURCES = 10  # CLAUDE.md §6, shared across the whole execution
MAX_EXCERPT_CHARS = 2_000

Hint = Annotated[str, Field(min_length=1, max_length=500)]


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    execution_id: str = Field(min_length=1, max_length=128)
    correlation_id: str = Field(min_length=1, max_length=128)
    change_id: str = Field(min_length=1, max_length=128)
    account_id: str = Field(min_length=1, max_length=128)
    source_url: HttpUrl
    hints: list[Hint] = Field(default=[], max_length=20, description="Changed text fragments")
    max_depth: int = Field(default=MAX_DEPTH, ge=0, le=MAX_DEPTH)
    max_resources: int = Field(default=MAX_RESOURCES, ge=1, le=MAX_RESOURCES)


class InvestigationStatus(StrEnum):
    COMPLETED = "COMPLETED"  # navigation ran; findings may be empty
    FAILED = "FAILED"  # the source page could not be investigated (e.g. HTTP 404, DNS error)


class Scenario(StrEnum):
    PAGE = "PAGE"  # the source page itself
    MODAL = "MODAL"
    DIAGRAM = "DIAGRAM"
    DEDICATED_PAGE = "DEDICATED_PAGE"


class Screenshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    screenshot_id: str
    storage_ref: str
    page_url: str
    depth: int
    step: int
    captured_at: UtcDatetime


class ExtractedContent(BaseModel):
    model_config = ConfigDict(frozen=True)

    scenario: Scenario
    page_url: str
    depth: int
    step: int
    label: str = Field(description="Element or page that produced the content")
    excerpt: str = Field(max_length=MAX_EXCERPT_CHARS)
    content_ref: str = Field(description="Full visible text in artifact storage")


class NavigationStep(BaseModel):
    model_config = ConfigDict(frozen=True)

    step: int
    action: str  # navigate | click | extract | screenshot
    target: str
    depth: int
    outcome: str  # ok | error | skipped
    detail: str = ""


class Tooling(BaseModel):
    """Versions of the tools behind an investigation (traceability, ADR 0011)."""

    model_config = ConfigDict(frozen=True)

    mcp_server: str
    adapter_contract: str
    mcp_calls: int = Field(ge=0)
    selector_model: str | None = None
    selector_prompt_version: str | None = None


class InvestigationResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    execution_id: str
    status: InvestigationStatus
    screenshots: list[Screenshot] = []
    extracted: list[ExtractedContent] = []
    discovered_urls: list[str] = []
    document_refs: list[str] = Field(default=[], max_length=MAX_RESOURCES)
    navigation: list[NavigationStep] = []
    selection: str = Field(default="", description="deterministic | llm | none")
    error: str | None = None
    # Added in v1.1 (optional, backwards compatible).
    investigation_id: str | None = None
    tooling: Tooling | None = None
    # Added in v1.2 (optional, backwards compatible): the changed item itself is a document
    # (its link points straight to a PDF/DOC). `document_refs` are the documents attached to or
    # linked from the detail view, collected for later processing (ADR 0018).
    detail_document_refs: list[str] = Field(default=[], max_length=MAX_RESOURCES)
