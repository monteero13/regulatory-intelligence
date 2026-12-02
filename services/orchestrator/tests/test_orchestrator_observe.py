import asyncio
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from orchestrator_fakes import FakeAssessments, FakeKnowledge, nodes

from orchestrator.graph import build_graph
from orchestrator.observe import summarize
from orchestrator.runner import WorkflowRunner


class Recorder:
    def __init__(self, fail: bool = False) -> None:
        self.events: list[dict[str, Any]] = []
        self.fail = fail

    async def record(self, event: dict[str, Any]) -> None:
        if self.fail:
            raise ConnectionError("mongo down")
        self.events.append(event)


def _run(recorder: Recorder, **overrides: Any) -> None:
    graph = build_graph(
        nodes(**overrides),
        InMemorySaver(),
        node_timeout_seconds=5,
        max_attempts=1,
        observer=recorder,
    )
    asyncio.run(WorkflowRunner(graph).run("chg-1", "ana", "corr"))


def test_every_executed_node_is_recorded_in_order() -> None:
    recorder = Recorder()
    _run(recorder)
    assert [e["node"] for e in recorder.events] == [
        "load_change",
        "filter_technical_noise",
        "retrieve_regulatory_context",
        "classify_relevance",
        "investigate_change",
        "discover_documents",
        "reassess_with_evidence",
        "aggregate_findings",
        "persist_results",
    ]
    classify = recorder.events[3]
    assert (
        classify["outcome"] == "ok"
        and classify["summary"]["classification"]["status"] == "RELEVANT"
    )
    assert recorder.events[2]["summary"]["knowledge_items"] == 1
    assert all(e["execution_id"] and e["duration_ms"] >= 0 for e in recorder.events)


def test_node_errors_are_recorded_and_still_raised() -> None:
    class Boom(FakeKnowledge):
        async def retrieve(self, change: Any) -> Any:
            raise LookupError("knowledge exploded")

    recorder = Recorder()
    with pytest.raises(LookupError):
        _run(recorder, knowledge=Boom())
    failed = recorder.events[-1]
    assert failed["node"] == "retrieve_regulatory_context" and failed["outcome"] == "error"
    assert "knowledge exploded" in failed["error"]


def test_observer_failure_never_breaks_the_workflow() -> None:
    store = FakeAssessments()
    _run(Recorder(fail=True), assessments=store)
    assert store.saved


def test_summary_is_small_and_readable() -> None:
    summary = summarize(
        {
            "classification": {
                "status": "AMBIGUOUS",
                "explanation": "x" * 5_000,
                "recommended_next_action": "INVESTIGATE",
            },
            "document_refs": ["a", "b"],
            "noise_reason": "substantive_change",
        }
    )
    assert summary["classification"]["status"] == "AMBIGUOUS"
    assert len(summary["classification"]["explanation"]) == 400
    assert (
        summary["document_refs"] == "2 item(s)" and summary["noise_reason"] == "substantive_change"
    )
