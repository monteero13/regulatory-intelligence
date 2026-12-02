"""Workflow scenarios end to end with fakes (CLAUDE.md §9) and an in-memory checkpointer."""

import asyncio
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from orchestrator_fakes import (
    NOISE_DIFF,
    FakeAssessments,
    FakeChanges,
    FakeClassifier,
    FakeInvestigator,
    FakeKnowledge,
    FakeScreener,
    change,
    classification,
    investigation,
    nodes,
)

from contracts import ClassificationStatus as S
from contracts.investigation import InvestigationResponse
from orchestrator.domain import NextAction
from orchestrator.graph import build_graph
from orchestrator.nodes import WorkflowNodes
from orchestrator.runner import RunOutcome, WorkflowRunner
from orchestrator.state import WorkflowStatus, execution_id_for


def _run(workflow_nodes: WorkflowNodes, change_id: str = "chg-1") -> RunOutcome:
    graph = build_graph(workflow_nodes, InMemorySaver(), node_timeout_seconds=5, max_attempts=2)
    return asyncio.run(WorkflowRunner(graph).run(change_id, "ana", "corr-1"))


def _assessment(store: FakeAssessments, change_id: str = "chg-1") -> dict[str, Any]:
    return store.saved[execution_id_for(change_id)]


def test_technical_noise_skips_knowledge_and_llm() -> None:
    store, knowledge = FakeAssessments(), FakeKnowledge()
    classifier = FakeClassifier(classification(S.RELEVANT))
    _run(
        nodes(
            changes=FakeChanges(change(NOISE_DIFF)),
            knowledge=knowledge,
            classifier=classifier,
            assessments=store,
        )
    )
    result = _assessment(store)
    assert result["final_result"]["status"] == S.TECHNICAL_NOISE
    assert result["workflow_status"] == WorkflowStatus.COMPLETED
    assert knowledge.calls == 0 and classifier.calls == 0


def test_not_relevant_change() -> None:
    store = FakeAssessments()
    _run(nodes(classifier=FakeClassifier(classification(S.NOT_RELEVANT)), assessments=store))
    assert _assessment(store)["final_result"]["status"] == S.NOT_RELEVANT


def test_relevant_change_records_traceability() -> None:
    store = FakeAssessments()
    _run(nodes(assessments=store))
    result = _assessment(store)
    assert result["final_result"]["status"] == S.RELEVANT
    assert result["classifier"] == "fake:model"
    assert result["prompt_version"] == "classify_relevance/v1"
    assert result["execution_id"] == execution_id_for("chg-1")


def test_ambiguous_with_browser_unavailable_is_pending_review() -> None:
    store = FakeAssessments()
    _run(
        nodes(
            classifier=FakeClassifier(classification(S.AMBIGUOUS, NextAction.INVESTIGATE)),
            investigator=FakeInvestigator(None),
            assessments=store,
        )
    )
    result = _assessment(store)
    assert result["final_result"]["status"] == S.PENDING_REVIEW
    assert result["workflow_status"] == WorkflowStatus.PENDING_REVIEW
    assert result["errors"][0]["node"] == "investigate_change"


def test_ambiguous_investigation_with_relevant_document() -> None:
    store = FakeAssessments()
    found = investigation("https://x.gov/a.pdf", "https://x.gov/b.pdf")
    _run(
        nodes(
            classifier=FakeClassifier(
                classification(S.AMBIGUOUS, NextAction.INVESTIGATE),
                reassessed=classification(S.RELEVANT),
            ),
            investigator=FakeInvestigator(found),
            screener=FakeScreener({"https://x.gov/a.pdf": False, "https://x.gov/b.pdf": True}),
            assessments=store,
        )
    )
    result = _assessment(store)
    assert result["final_result"]["status"] == S.RELEVANT
    assert [d["document_ref"] for d in result["final_result"]["document_results"]] == [
        "https://x.gov/a.pdf",
        "https://x.gov/b.pdf",
    ]


def test_failed_document_does_not_stop_others_and_needs_review() -> None:
    store = FakeAssessments()
    found = investigation("https://x.gov/a.pdf", "https://x.gov/b.pdf")
    _run(
        nodes(
            classifier=FakeClassifier(
                classification(S.RELEVANT, NextAction.SCREEN_DOCUMENTS),
                reassessed=classification(S.NOT_RELEVANT),
            ),
            investigator=FakeInvestigator(found),
            screener=FakeScreener({"https://x.gov/a.pdf": "down", "https://x.gov/b.pdf": False}),
            assessments=store,
        )
    )
    result = _assessment(store)
    assert len(result["final_result"]["document_results"]) == 2
    assert result["final_result"]["status"] == S.PENDING_REVIEW


def test_knowledge_unavailable_is_recoverable_error_not_irrelevance() -> None:
    store = FakeAssessments()
    classifier = FakeClassifier(classification(S.NOT_RELEVANT))
    _run(nodes(knowledge=FakeKnowledge(fail=True), classifier=classifier, assessments=store))
    result = _assessment(store)
    assert result["final_result"]["status"] == S.ERROR
    assert result["workflow_status"] == WorkflowStatus.FAILED
    assert result["final_result"]["classification"]["recommended_next_action"] == "RETRY"
    assert classifier.calls == 0


def test_missing_change_is_error() -> None:
    store = FakeAssessments()
    _run(nodes(changes=FakeChanges(), assessments=store))
    assert _assessment(store)["final_result"]["status"] == S.ERROR


def test_duplicate_execution_is_skipped() -> None:
    store, classifier = FakeAssessments(), FakeClassifier(classification(S.RELEVANT))
    workflow_nodes = nodes(classifier=classifier, assessments=store)
    graph = build_graph(workflow_nodes, InMemorySaver(), node_timeout_seconds=5, max_attempts=2)
    runner = WorkflowRunner(graph)
    assert asyncio.run(runner.run("chg-1", "ana", "c")) == RunOutcome.COMPLETED
    assert asyncio.run(runner.run("chg-1", "ana", "c")) == RunOutcome.DUPLICATE
    assert classifier.calls == 1


def test_large_diff_never_enters_state() -> None:
    store = FakeAssessments()
    big = "@@ -1 +1 @@\n+" + "Regulation text " * 5_000 + "\n"
    workflow_nodes = nodes(changes=FakeChanges(change(big)), assessments=store)
    graph = build_graph(workflow_nodes, InMemorySaver(), node_timeout_seconds=5, max_attempts=2)
    asyncio.run(WorkflowRunner(graph).run("chg-1", "ana", "c"))
    state = asyncio.run(
        graph.aget_state({"configurable": {"thread_id": execution_id_for("chg-1")}})
    )
    assert "Regulation text Regulation text" not in str(state.values)


def test_investigation_request_carries_hints_and_ids() -> None:
    investigator = FakeInvestigator(investigation(status="FAILED"))
    store = FakeAssessments()
    _run(
        nodes(
            classifier=FakeClassifier(classification(S.AMBIGUOUS, NextAction.INVESTIGATE)),
            investigator=investigator,
            assessments=store,
        )
    )
    [request] = investigator.requests
    assert request.execution_id == execution_id_for("chg-1")
    assert request.account_id == "ana" and request.correlation_id == "corr-1"
    assert "NOx limit: 3 mg/m3" in request.hints
    assert _assessment(store)["final_result"]["status"] == S.PENDING_REVIEW  # FAILED investigation


def test_investigation_summary_in_state_has_references_not_excerpts() -> None:
    response = InvestigationResponse.model_validate(
        {
            "execution_id": "e",
            "status": "COMPLETED",
            "extracted": [
                {
                    "scenario": "MODAL",
                    "page_url": "https://x",
                    "depth": 0,
                    "step": 2,
                    "label": "Details",
                    "excerpt": "LONG MODAL TEXT " * 100,
                    "content_ref": "artifact://extracted/e/step-2.txt",
                }
            ],
        }
    )
    store = FakeAssessments()
    _run(
        nodes(
            classifier=FakeClassifier(classification(S.AMBIGUOUS, NextAction.INVESTIGATE)),
            investigator=FakeInvestigator(response),
            assessments=store,
        )
    )
    stored = _assessment(store)["final_result"]["investigation"]
    assert stored["extracted"][0]["content_ref"] == "artifact://extracted/e/step-2.txt"
    assert "LONG MODAL TEXT" not in str(stored)


def test_screening_requests_carry_knowledge_terms_and_ids() -> None:
    screener = FakeScreener({"https://x.gov/a.pdf": True})
    _run(
        nodes(
            classifier=FakeClassifier(classification(S.RELEVANT, NextAction.SCREEN_DOCUMENTS)),
            investigator=FakeInvestigator(investigation("https://x.gov/a.pdf")),
            screener=screener,
        )
    )
    [request] = screener.requests
    assert request.parameters == ["NOx limit"]  # from FakeKnowledge context
    assert request.execution_id == execution_id_for("chg-1")
    assert request.change_id == "chg-1"


class FakeEvidence:
    def __init__(self, texts: dict[str, str]) -> None:
        self.texts = texts

    def read_text(self, ref: str) -> str | None:
        return self.texts.get(ref)


def _detail_investigation() -> InvestigationResponse:
    return InvestigationResponse.model_validate(
        {
            "execution_id": "e",
            "status": "COMPLETED",
            "extracted": [
                {
                    "scenario": "DEDICATED_PAGE",
                    "page_url": "https://x.gov/detail",
                    "depth": 1,
                    "step": 3,
                    "label": "Consultation",
                    "excerpt": "short",
                    "content_ref": "artifact://extracted/e/step-3.txt",
                }
            ],
        }
    )


def test_not_relevant_changes_are_investigated_too() -> None:
    investigator = FakeInvestigator()
    _run(
        nodes(classifier=FakeClassifier(classification(S.NOT_RELEVANT)), investigator=investigator)
    )
    assert len(investigator.requests) == 1


def test_reassessment_receives_detail_view_and_document_findings_and_decides() -> None:
    from dataclasses import replace

    classifier = FakeClassifier(
        classification(S.AMBIGUOUS, NextAction.INVESTIGATE), reassessed=classification(S.RELEVANT)
    )
    store = FakeAssessments()
    base = nodes(
        classifier=classifier,
        investigator=FakeInvestigator(_detail_investigation()),
        assessments=store,
    )
    workflow_nodes = replace(
        base, evidence=FakeEvidence({"artifact://extracted/e/step-3.txt": "New SAR limits apply"})
    )
    _run(workflow_nodes)
    [evidence] = classifier.evidence
    assert evidence == [
        ("DEDICATED_PAGE · Consultation · https://x.gov/detail", "New SAR limits apply")
    ]
    result = _assessment(store)
    assert result["final_result"]["status"] == S.RELEVANT
    assert result["final_result"]["reason"] == "reassessed with investigated evidence"


def test_direct_pdf_url_skips_the_browser_and_is_screened() -> None:
    investigator = FakeInvestigator()
    screener = FakeScreener({"https://x.gov/rules.pdf": True})
    _run(
        nodes(
            changes=FakeChanges(
                change().model_copy(update={"source_url": "https://x.gov/rules.pdf"})
            ),
            investigator=investigator,
            screener=screener,
        )
    )
    assert investigator.requests == []
    assert [str(r.document_url) for r in screener.requests] == ["https://x.gov/rules.pdf"]


def test_failed_investigation_cannot_confirm_relevance() -> None:
    store = FakeAssessments()
    _run(nodes(investigator=FakeInvestigator(None), assessments=store))  # initial RELEVANT
    final = _assessment(store)["final_result"]
    assert final["status"] == S.PENDING_REVIEW
    assert final["reason"] == "investigation failed: relevance not confirmed"


def test_relevant_document_rejected_by_reassessment_goes_to_review() -> None:
    from orchestrator.nodes import decide

    state: Any = {
        "classification": {"status": S.NOT_RELEVANT},
        "reassessment": {"status": S.NOT_RELEVANT},
        "document_results": [{"relevant": True}],
    }
    assert decide(state) == (
        S.PENDING_REVIEW,
        "a linked document looks relevant but the change does not",
    )
    state["reassessment"] = None
    assert decide(state) == (S.RELEVANT, "relevant document found")


def test_attached_documents_are_collected_not_screened() -> None:
    store = FakeAssessments()
    screener = FakeScreener({})
    found = investigation(attached=("https://x.gov/annex.pdf",))
    _run(nodes(investigator=FakeInvestigator(found), screener=screener, assessments=store))
    assert screener.requests == []
    assert _assessment(store)["final_result"]["document_refs"] == ["https://x.gov/annex.pdf"]
