"""Dependencies of the workflow nodes. Implementations live in adapters; tests use fakes."""

from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from orchestrator.domain import ChangeInput, ClassificationResult, RegulatoryContext


class DependencyUnavailable(Exception):
    """A dependency (MCP server, browser, documents service) cannot serve the request.

    Recoverable: the workflow records it and ends in PENDING_REVIEW or ERROR, never as
    NOT_RELEVANT.
    """


class InvestigationResult(BaseModel):
    """Browser service output (contract finalized in Phase 4). References only."""

    model_config = ConfigDict(frozen=True)

    status: str = Field(min_length=1)
    screenshot_refs: list[str] = []
    discovered_urls: list[str] = []
    document_refs: list[str] = Field(default=[], max_length=10)  # CLAUDE.md §6 resource limit
    extracted_content_ref: str | None = None


class ScreeningResult(BaseModel):
    """Documents service output (contract finalized in Phase 5)."""

    model_config = ConfigDict(frozen=True)

    document_ref: str
    relevant: bool | None  # None = could not be screened
    summary: str = ""
    error: str | None = None


class ChangeReader(Protocol):
    async def load(self, change_id: str) -> ChangeInput | None: ...


class KnowledgeProvider(Protocol):
    async def retrieve(self, change: ChangeInput) -> RegulatoryContext: ...


class Classifier(Protocol):
    async def classify(
        self, change: ChangeInput, context: RegulatoryContext
    ) -> ClassificationResult: ...


class Investigator(Protocol):
    async def investigate(self, change: ChangeInput, execution_id: str) -> InvestigationResult: ...


class DocumentScreener(Protocol):
    async def screen(self, document_ref: str, execution_id: str) -> ScreeningResult: ...


class AssessmentStore(Protocol):
    async def save(self, assessment: dict[str, Any]) -> None: ...


class UnavailableInvestigator:
    """Until the browser service exists (Phase 4): every investigation is unavailable."""

    async def investigate(self, change: ChangeInput, execution_id: str) -> InvestigationResult:
        raise DependencyUnavailable("browser service not implemented yet (Phase 4)")


class UnavailableScreener:
    """Until the documents service exists (Phase 5)."""

    async def screen(self, document_ref: str, execution_id: str) -> ScreeningResult:
        raise DependencyUnavailable("documents service not implemented yet (Phase 5)")
