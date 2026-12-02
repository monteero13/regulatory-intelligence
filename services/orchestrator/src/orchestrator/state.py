"""LangGraph workflow state (CLAUDE.md §5). References and bounded metadata only.

No diff text, PDFs, screenshots or extracted text: nodes read large data by reference
(`change_id`, storage references). Values are JSON-compatible so checkpoints stay portable.
"""

import operator
from enum import StrEnum
from typing import Annotated, Any, NotRequired, TypedDict
from uuid import UUID, uuid5

# Fixed namespace: the same change always maps to the same execution (and checkpoint thread).
EXECUTION_NAMESPACE = UUID("3f9b6c1e-7a2d-4e5f-8b9c-0d1e2f3a4b5c")


class WorkflowStatus(StrEnum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PENDING_REVIEW = "PENDING_REVIEW"
    FAILED = "FAILED"


class ErrorRecord(TypedDict):
    node: str
    kind: str  # "technical" | "unavailable" | "validation"
    message: str


class WorkflowState(TypedDict):
    # Business identifiers
    execution_id: str
    correlation_id: str
    change_id: str
    account_id: str
    # Change metadata (loaded by reference, never the diff itself)
    source_url: NotRequired[str]
    # Results (model_dump(mode="json") of domain models)
    noise_reason: NotRequired[str]
    regulatory_context: NotRequired[dict[str, Any] | None]
    classification: NotRequired[dict[str, Any] | None]  # initial, from the change only
    reassessment: NotRequired[dict[str, Any] | None]  # final, with investigated evidence
    investigation: NotRequired[dict[str, Any] | None]
    document_refs: NotRequired[list[str]]  # attached/linked: collected for later processing
    detail_document_refs: NotRequired[list[str]]  # the change itself is a document: screened
    document_results: NotRequired[list[dict[str, Any]]]
    # Processing
    status: NotRequired[WorkflowStatus]
    errors: Annotated[list[ErrorRecord], operator.add]
    final_result: NotRequired[dict[str, Any] | None]


def execution_id_for(change_id: str) -> str:
    return str(uuid5(EXECUTION_NAMESPACE, change_id))


def initial_state(change_id: str, account_id: str, correlation_id: str) -> WorkflowState:
    return WorkflowState(
        execution_id=execution_id_for(change_id),
        correlation_id=correlation_id,
        change_id=change_id,
        account_id=account_id,
        status=WorkflowStatus.RUNNING,
        errors=[],
    )
