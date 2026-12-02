"""Test doubles for workflow ports (shared by orchestrator unit tests)."""

from typing import Any

from contracts import ClassificationStatus
from contracts.investigation import InvestigationRequest, InvestigationResponse
from contracts.screening import ScreeningRequest, ScreeningResponse, ScreeningStatus
from orchestrator.domain import (
    ChangeInput,
    ClassificationResult,
    Confidence,
    ContextItem,
    ContextKind,
    NextAction,
    RegulatoryContext,
)
from orchestrator.nodes import WorkflowNodes
from orchestrator.ports import DependencyUnavailable

SUBSTANTIVE_DIFF = "@@ -1 +1 @@\n-NOx limit: 5 mg/m3\n+NOx limit: 3 mg/m3\n"
NOISE_DIFF = "@@ -1 +1 @@\n-© 2025 Ministry\n+© 2026 Ministry\n"


def change(diff: str | None = SUBSTANTIVE_DIFF, change_id: str = "chg-1") -> ChangeInput:
    return ChangeInput(change_id=change_id, source_url="https://www.example.gov/x", diff=diff)


def classification(
    status: ClassificationStatus, action: NextAction = NextAction.PERSIST
) -> ClassificationResult:
    return ClassificationResult(
        status=status,
        explanation="test",
        confidence=Confidence.MEDIUM,
        recommended_next_action=action,
        classifier="fake:model",
        prompt_version="classify_relevance/v1",
    )


class FakeChanges:
    def __init__(self, *changes: ChangeInput) -> None:
        self.by_id = {c.change_id: c for c in changes}

    async def load(self, change_id: str) -> ChangeInput | None:
        return self.by_id.get(change_id)


class FakeKnowledge:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    async def retrieve(self, change: ChangeInput) -> RegulatoryContext:
        self.calls += 1
        if self.fail:
            raise DependencyUnavailable("knowledge MCP down")
        return RegulatoryContext(
            items=[ContextItem(kind=ContextKind.PARAMETER, reference="p:1", content="NOx limit")]
        )


class FakeClassifier:
    """`reassessed`: final verdict with evidence (defaults to the initial result)."""

    def __init__(
        self, result: ClassificationResult, reassessed: ClassificationResult | None = None
    ) -> None:
        self.result = result
        self.reassessed = reassessed
        self.calls = 0
        self.evidence: list[list[tuple[str, str]]] = []

    async def classify(
        self, change: ChangeInput, context: RegulatoryContext
    ) -> ClassificationResult:
        self.calls += 1
        return self.result

    async def reassess(
        self,
        change: ChangeInput,
        context: RegulatoryContext,
        initial: ClassificationResult,
        evidence: list[tuple[str, str]],
    ) -> ClassificationResult:
        self.evidence.append(evidence)
        return self.reassessed or self.result


class FakeInvestigator:
    """Default: a completed investigation without findings. `None`: browser service down."""

    def __init__(self, result: InvestigationResponse | str | None = "completed") -> None:
        self.result: InvestigationResponse | None = (
            investigation() if result == "completed" else result  # type: ignore[assignment]
        )
        self.requests: list[InvestigationRequest] = []

    async def investigate(self, request: InvestigationRequest) -> InvestigationResponse:
        self.requests.append(request)
        if self.result is None:
            raise DependencyUnavailable("browser down")
        return self.result


def investigation(
    *detail_refs: str, attached: tuple[str, ...] = (), status: str = "COMPLETED"
) -> InvestigationResponse:
    """`detail_refs`: the changed item is a document (screened); `attached`: collected only."""
    return InvestigationResponse.model_validate(
        {
            "execution_id": "e",
            "status": status,
            "detail_document_refs": list(detail_refs),
            "document_refs": list(attached),
        }
    )


class FakeScreener:
    """relevance per URL; the special value "down" simulates an unavailable service."""

    def __init__(self, relevance: dict[str, bool | str | None]) -> None:
        self.relevance = relevance
        self.requests: list[ScreeningRequest] = []

    async def screen(self, request: ScreeningRequest) -> ScreeningResponse:
        self.requests.append(request)
        relevant = self.relevance[str(request.document_url)]
        if relevant == "down":
            raise DependencyUnavailable("documents down")
        return ScreeningResponse(
            document_url=str(request.document_url),
            status=ScreeningStatus.SCREENED,
            relevant=relevant if isinstance(relevant, bool) else None,
        )


class FakeAssessments:
    def __init__(self) -> None:
        self.saved: dict[str, dict[str, Any]] = {}

    async def save(self, assessment: dict[str, Any]) -> None:
        self.saved[assessment["_id"]] = assessment


def nodes(
    *,
    changes: FakeChanges | None = None,
    knowledge: FakeKnowledge | None = None,
    classifier: FakeClassifier | None = None,
    investigator: FakeInvestigator | None = None,
    screener: FakeScreener | None = None,
    assessments: FakeAssessments | None = None,
) -> WorkflowNodes:
    return WorkflowNodes(
        changes=changes or FakeChanges(change()),
        knowledge=knowledge or FakeKnowledge(),
        classifier=classifier or FakeClassifier(classification(ClassificationStatus.RELEVANT)),
        investigator=investigator or FakeInvestigator(),
        screener=screener or FakeScreener({}),
        assessments=assessments or FakeAssessments(),
    )
