"""Regulatory workflow graph: explicit nodes, conditional edges, bounded retries and timeouts."""

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy
from pydantic import ValidationError

from contracts import ClassificationStatus
from orchestrator.nodes import WorkflowNodes
from orchestrator.observe import Node, NodeObserver, observed
from orchestrator.ports import DependencyUnavailable
from orchestrator.state import WorkflowState

AGGREGATE = "aggregate_findings"
REASSESS = "reassess_with_evidence"


def _transient(exc: Exception) -> bool:
    """Retry I/O hiccups; never retry business/validation outcomes or known unavailability."""
    return not isinstance(exc, DependencyUnavailable | ValidationError | LookupError | ValueError)


def _has_classification(state: WorkflowState) -> bool:
    return bool(state.get("classification"))


def route_after_load(state: WorkflowState) -> str:
    return AGGREGATE if _has_classification(state) else "filter_technical_noise"


def route_after_noise(state: WorkflowState) -> str:
    return AGGREGATE if _has_classification(state) else "retrieve_regulatory_context"


def route_after_context(state: WorkflowState) -> str:
    return AGGREGATE if _has_classification(state) else "classify_relevance"


def route_after_classification(state: WorkflowState) -> str:
    """Every substantive change is investigated before the final decision (ADR 0017)."""
    classification = state.get("classification") or {}
    if classification.get("status") == ClassificationStatus.ERROR:
        return AGGREGATE
    return "investigate_change"


def route_after_discovery(state: WorkflowState) -> str:
    return "screen_documents" if state.get("detail_document_refs") else REASSESS


def build_graph(
    nodes: WorkflowNodes,
    checkpointer: BaseCheckpointSaver[Any] | None,
    *,
    node_timeout_seconds: float,
    max_attempts: int,
    observer: NodeObserver | None = None,
) -> CompiledStateGraph[WorkflowState, None, WorkflowState, WorkflowState]:
    retry = RetryPolicy(max_attempts=max_attempts, retry_on=_transient)

    def step(node: Node) -> Any:  # Any: LangGraph's add_node overloads use internal protocols
        return observed(node, observer)

    graph = StateGraph(WorkflowState)
    graph.add_node(
        "load_change", step(nodes.load_change), retry_policy=retry, timeout=node_timeout_seconds
    )
    graph.add_node(
        "filter_technical_noise",
        step(nodes.filter_technical_noise),
        retry_policy=retry,
        timeout=node_timeout_seconds,
    )
    graph.add_node(
        "retrieve_regulatory_context",
        step(nodes.retrieve_regulatory_context),
        retry_policy=retry,
        timeout=node_timeout_seconds,
    )
    # The classifier has its own timeout/retry budget per LLM call.
    graph.add_node("classify_relevance", step(nodes.classify_relevance), retry_policy=retry)
    # Bounded by the browser client timeout (above the browser's own investigation budget).
    graph.add_node("investigate_change", step(nodes.investigate_change), retry_policy=retry)
    graph.add_node("discover_documents", step(nodes.discover_documents))
    graph.add_node("screen_documents", step(nodes.screen_documents), retry_policy=retry)
    # Bounded by the classifier's own per-call timeout and retries.
    graph.add_node(REASSESS, step(nodes.reassess_with_evidence), retry_policy=retry)
    graph.add_node(AGGREGATE, step(nodes.aggregate_findings))
    graph.add_node(
        "persist_results",
        step(nodes.persist_results),
        retry_policy=retry,
        timeout=node_timeout_seconds,
    )

    graph.add_edge(START, "load_change")
    graph.add_conditional_edges("load_change", route_after_load)
    graph.add_conditional_edges("filter_technical_noise", route_after_noise)
    graph.add_conditional_edges("retrieve_regulatory_context", route_after_context)
    graph.add_conditional_edges("classify_relevance", route_after_classification)
    graph.add_edge("investigate_change", "discover_documents")
    graph.add_conditional_edges("discover_documents", route_after_discovery)
    graph.add_edge("screen_documents", REASSESS)
    graph.add_edge(REASSESS, AGGREGATE)
    graph.add_edge(AGGREGATE, "persist_results")
    graph.add_edge("persist_results", END)
    return graph.compile(checkpointer=checkpointer)
