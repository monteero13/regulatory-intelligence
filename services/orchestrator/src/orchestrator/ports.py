"""Dependencies of the workflow nodes. Implementations live in adapters; tests use fakes."""

from typing import Any, Protocol

from contracts.investigation import InvestigationRequest, InvestigationResponse
from contracts.screening import ScreeningRequest, ScreeningResponse
from orchestrator.domain import ChangeInput, ClassificationResult, RegulatoryContext


class DependencyUnavailable(Exception):
    """A dependency (MCP server, browser, documents service) cannot serve the request.

    Recoverable: the workflow records it and ends in PENDING_REVIEW or ERROR, never as
    NOT_RELEVANT.
    """


class ChangeReader(Protocol):
    async def load(self, change_id: str) -> ChangeInput | None: ...


class KnowledgeProvider(Protocol):
    async def retrieve(self, change: ChangeInput) -> RegulatoryContext: ...


class Classifier(Protocol):
    async def classify(
        self, change: ChangeInput, context: RegulatoryContext
    ) -> ClassificationResult: ...

    async def reassess(
        self,
        change: ChangeInput,
        context: RegulatoryContext,
        initial: ClassificationResult,
        evidence: list[tuple[str, str]],
    ) -> ClassificationResult: ...


class EvidenceReader(Protocol):
    """Reads investigated content (artifact references) for the reassessment."""

    def read_text(self, ref: str) -> str | None: ...


class Investigator(Protocol):
    async def investigate(self, request: InvestigationRequest) -> InvestigationResponse: ...


class DocumentScreener(Protocol):
    async def screen(self, request: ScreeningRequest) -> ScreeningResponse: ...


class AssessmentStore(Protocol):
    async def save(self, assessment: dict[str, Any]) -> None: ...


class UnavailableInvestigator:
    """Used when BROWSER_URL is not configured: every investigation is unavailable."""

    async def investigate(self, request: InvestigationRequest) -> InvestigationResponse:
        raise DependencyUnavailable("browser service not configured (BROWSER_URL)")


class UnavailableScreener:
    """Used when DOCUMENTS_URL is not configured: every screening is unavailable."""

    async def screen(self, request: ScreeningRequest) -> ScreeningResponse:
        raise DependencyUnavailable("documents service not configured (DOCUMENTS_URL)")
