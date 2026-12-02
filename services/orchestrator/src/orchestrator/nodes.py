"""Workflow nodes. One responsibility each; dependencies injected through WorkflowNodes."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from contracts import ClassificationStatus
from contracts.investigation import InvestigationRequest, InvestigationResponse
from contracts.screening import MAX_CONTEXT_TERMS, ScreeningRequest, ScreeningResponse
from orchestrator import noise
from orchestrator.domain import (
    ChangeInput,
    ClassificationResult,
    Confidence,
    ContextKind,
    NextAction,
    RegulatoryContext,
)
from orchestrator.metrics import ASSESSMENTS, NODE_ERRORS
from orchestrator.ports import (
    AssessmentStore,
    ChangeReader,
    Classifier,
    DependencyUnavailable,
    DocumentScreener,
    Investigator,
    KnowledgeProvider,
)
from orchestrator.state import ErrorRecord, WorkflowState, WorkflowStatus

logger = logging.getLogger(__name__)

MAX_CONTEXT_ITEMS = 50
MAX_CONTEXT_CHARS = 1_000
MAX_DOCUMENTS = 10  # CLAUDE.md §6: max resources per execution
MAX_HINTS = 20
MAX_HINT_CHARS = 500
MAX_DISCOVERED_URLS = 20

Update = dict[str, Any]


def _error(node: str, kind: str, message: str) -> ErrorRecord:
    return ErrorRecord(node=node, kind=kind, message=message[:500])


def _error_result(classifier: str, explanation: str, error: str) -> dict[str, Any]:
    return ClassificationResult(
        status=ClassificationStatus.ERROR,
        explanation=explanation,
        confidence=Confidence.LOW,
        recommended_next_action=NextAction.RETRY,
        classifier=classifier,
        error=error[:500],
    ).model_dump(mode="json")


@dataclass(frozen=True)
class WorkflowNodes:
    changes: ChangeReader
    knowledge: KnowledgeProvider
    classifier: Classifier
    investigator: Investigator
    screener: DocumentScreener
    assessments: AssessmentStore

    async def _change(self, state: WorkflowState) -> ChangeInput:
        change = await self.changes.load(state["change_id"])
        if change is None:
            raise LookupError(f"change {state['change_id']} not found")
        return change

    async def load_change(self, state: WorkflowState) -> Update:
        change = await self.changes.load(state["change_id"])
        if change is None:
            message = f"change {state['change_id']} not found in changes"
            return {
                "errors": [_error("load_change", "validation", message)],
                "classification": _error_result("load_change", "Change not found.", message),
            }
        return {"source_url": str(change.source_url)}

    async def filter_technical_noise(self, state: WorkflowState) -> Update:
        verdict = noise.evaluate(await self._change(state))
        update: Update = {"noise_reason": verdict.reason}
        if verdict.is_noise:
            update["classification"] = noise.to_result(verdict).model_dump(mode="json")
        return update

    async def retrieve_regulatory_context(self, state: WorkflowState) -> Update:
        try:
            context = await self.knowledge.retrieve(await self._change(state))
        except DependencyUnavailable as exc:
            return {
                "errors": [_error("retrieve_regulatory_context", "unavailable", str(exc))],
                "classification": _error_result(
                    "knowledge", "Regulatory knowledge unavailable; not assessed.", str(exc)
                ),
            }
        bounded = RegulatoryContext(
            items=[
                item.model_copy(update={"content": item.content[:MAX_CONTEXT_CHARS]})
                for item in context.items[:MAX_CONTEXT_ITEMS]
            ]
        )
        return {"regulatory_context": bounded.model_dump(mode="json")}

    async def classify_relevance(self, state: WorkflowState) -> Update:
        context = RegulatoryContext.model_validate(state.get("regulatory_context") or {})
        result = await self.classifier.classify(await self._change(state), context)
        return {"classification": result.model_dump(mode="json")}

    async def investigate_change(self, state: WorkflowState) -> Update:
        change = await self._change(state)
        request = InvestigationRequest(
            execution_id=state["execution_id"],
            correlation_id=state["correlation_id"],
            change_id=state["change_id"],
            account_id=state["account_id"],
            source_url=change.source_url,
            hints=investigation_hints(change),
        )
        try:
            response = await self.investigator.investigate(request)
        except DependencyUnavailable as exc:
            return {
                "investigation": {"status": "UNAVAILABLE"},
                "errors": [_error("investigate_change", "unavailable", str(exc))],
            }
        return {"investigation": summarize_investigation(response)}

    async def discover_documents(self, state: WorkflowState) -> Update:
        refs = (state.get("investigation") or {}).get("document_refs") or []
        unique = list(dict.fromkeys(refs))[:MAX_DOCUMENTS]
        return {"document_refs": unique}

    async def screen_documents(self, state: WorkflowState) -> Update:
        context = RegulatoryContext.model_validate(state.get("regulatory_context") or {})
        technologies = knowledge_terms(context, ContextKind.TECHNOLOGY)
        parameters = knowledge_terms(context, ContextKind.PARAMETER)
        results: list[dict[str, Any]] = []
        errors: list[ErrorRecord] = []
        for url in state.get("document_refs", []):
            request = ScreeningRequest(
                execution_id=state["execution_id"],
                correlation_id=state["correlation_id"],
                change_id=state["change_id"],
                account_id=state["account_id"],
                document_url=url,
                technologies=technologies[:MAX_CONTEXT_TERMS],
                parameters=parameters[:MAX_CONTEXT_TERMS],
            )
            try:
                results.append(summarize_screening(await self.screener.screen(request)))
            except DependencyUnavailable as exc:
                # One failed document never stops the others.
                results.append({"document_ref": url, "relevant": None, "error": str(exc)[:500]})
                errors.append(_error("screen_documents", "unavailable", f"{url}: {exc}"))
        return {"document_results": results, "errors": errors}

    async def aggregate_findings(self, state: WorkflowState) -> Update:
        status, reason = decide(state)
        workflow_status = {
            ClassificationStatus.ERROR: WorkflowStatus.FAILED,
            ClassificationStatus.PENDING_REVIEW: WorkflowStatus.PENDING_REVIEW,
        }.get(status, WorkflowStatus.COMPLETED)
        return {
            "status": workflow_status,
            "final_result": {
                "status": status,
                "reason": reason,
                "classification": state.get("classification"),
                "investigation": state.get("investigation"),
                "document_results": state.get("document_results", []),
            },
        }

    async def persist_results(self, state: WorkflowState) -> Update:
        classification = state.get("classification") or {}
        await self.assessments.save(
            {
                "_id": state["execution_id"],
                "execution_id": state["execution_id"],
                "change_id": state["change_id"],
                "account_id": state["account_id"],
                "correlation_id": state["correlation_id"],
                "source_url": state.get("source_url"),
                "workflow_status": state.get("status"),
                "final_result": state.get("final_result"),
                "errors": state.get("errors", []),
                "classifier": classification.get("classifier"),
                "prompt_version": classification.get("prompt_version"),
                "updated_at": datetime.now(UTC),
            }
        )
        final_status = (state.get("final_result") or {}).get("status")
        ASSESSMENTS.labels(str(final_status)).inc()
        for error in state.get("errors", []):
            NODE_ERRORS.labels(error["node"], error["kind"]).inc()
        logger.info("Assessment persisted: %s", final_status)
        return {}


def knowledge_terms(context: RegulatoryContext, kind: ContextKind) -> list[str]:
    """Individual search terms: items group synonyms/translations as "a / b / c"."""
    terms: list[str] = []
    for item in context.items:
        if item.kind is not kind:
            continue
        for term in item.content.replace(";", " / ").split(" / "):
            term = term.strip()
            if len(term) >= 3 and term.casefold() not in {t.casefold() for t in terms}:
                terms.append(term)
    return terms


def investigation_hints(change: ChangeInput) -> list[str]:
    """Changed text fragments (+ monitoring summary) that guide element selection."""
    fragments = [f for f in noise.changed_fragments(change.diff or "") if f]
    if change.summary:
        fragments.insert(0, change.summary)
    unique = list(dict.fromkeys(f[:MAX_HINT_CHARS] for f in fragments))
    return unique[:MAX_HINTS]


def summarize_investigation(response: InvestigationResponse) -> dict[str, Any]:
    """References and metadata only: excerpts stay in the response/artifacts, not in state."""
    return {
        "status": response.status,
        "error": response.error,
        "selection": response.selection,
        "screenshot_refs": [s.storage_ref for s in response.screenshots],
        "extracted": [
            {
                "scenario": e.scenario,
                "page_url": e.page_url,
                "label": e.label,
                "content_ref": e.content_ref,
            }
            for e in response.extracted
        ],
        "document_refs": response.document_refs,
        "discovered_urls": response.discovered_urls[:MAX_DISCOVERED_URLS],
        "navigation_steps": len(response.navigation),
    }


def summarize_screening(response: ScreeningResponse) -> dict[str, Any]:
    """References and verdict only: findings with quotes live in the documents service."""
    return {
        "document_ref": response.document_url,
        "status": response.status,
        "relevant": response.relevant,
        "screening_id": response.screening_id,
        "document_sha256": response.document_sha256,
        "storage_ref": response.storage_ref,
        "findings_count": len(response.findings),
        "coverage_complete": response.coverage_complete,
        "reused": response.reused,
        "error": response.error,
    }


def decide(state: WorkflowState) -> tuple[ClassificationStatus, str]:
    """Final decision from classification, investigation and screening. Pure function."""
    classification = state.get("classification")
    if not classification:
        return ClassificationStatus.ERROR, "no classification produced"
    status = ClassificationStatus(classification["status"])
    investigation = state.get("investigation")
    if investigation is None:
        return status, "classification"

    if investigation.get("status") != "COMPLETED":
        return ClassificationStatus.PENDING_REVIEW, "investigation did not complete"
    screened = state.get("document_results", [])
    if any(r["relevant"] is None for r in screened):
        return ClassificationStatus.PENDING_REVIEW, "some documents could not be screened"
    if any(r["relevant"] for r in screened):
        return ClassificationStatus.RELEVANT, "relevant document found"
    if status == ClassificationStatus.RELEVANT:
        return ClassificationStatus.RELEVANT, "classification (no relevant documents found)"
    # Ambiguous page, nothing conclusive found: a human decides (re-classification of
    # investigated content arrives with the browser service, Phase 4).
    return ClassificationStatus.PENDING_REVIEW, "investigation found no conclusive evidence"
