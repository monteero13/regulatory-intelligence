"""Per-node execution timeline (ADR 0015): what each graph node did, how long, and why."""

import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from functools import wraps
from typing import Any, Protocol

from orchestrator.state import WorkflowState

MAX_TEXT = 400

Node = Callable[[WorkflowState], Awaitable[dict[str, Any]]]


class NodeObserver(Protocol):
    async def record(self, event: dict[str, Any]) -> None: ...


def summarize(update: dict[str, Any]) -> dict[str, Any]:
    """Small, readable digest of a node's state update (never full documents or diffs)."""
    summary: dict[str, Any] = {}
    for key, value in update.items():
        if key == "errors":
            if value:
                summary["errors"] = [f"{e['node']}: {e['message'][:MAX_TEXT]}" for e in value]
        elif key in ("classification", "reassessment") and value:
            summary[key] = {
                k: (str(value.get(k))[:MAX_TEXT] if value.get(k) is not None else None)
                for k in (
                    "status",
                    "recommended_next_action",
                    "confidence",
                    "explanation",
                    "classifier",
                )
            }
        elif key == "regulatory_context" and value:
            summary["knowledge_items"] = len(value.get("items", []))
        elif key == "investigation" and value:
            summary["investigation"] = {
                "status": value.get("status"),
                "selection": value.get("selection"),
                "screenshots": len(value.get("screenshot_refs") or []),
                "documents": len(value.get("document_refs") or []),
                "detail_documents": len(value.get("detail_document_refs") or []),
            }
        elif key == "document_results":
            summary["documents"] = [
                {
                    "document": r.get("document_ref"),
                    "relevant": r.get("relevant"),
                    "status": r.get("status"),
                }
                for r in value
            ]
        elif key == "final_result" and value:
            summary["final"] = {"status": value.get("status"), "reason": value.get("reason")}
        elif isinstance(value, str | int | float | bool) or value is None:
            summary[key] = value if not isinstance(value, str) else value[:MAX_TEXT]
        elif isinstance(value, list):
            summary[key] = f"{len(value)} item(s)"
    return summary


def observed(node: Node, observer: NodeObserver | None) -> Node:
    if observer is None:
        return node
    name = node.__name__

    @wraps(node)
    async def run(state: WorkflowState) -> dict[str, Any]:
        started_at = datetime.now(UTC)
        started = time.monotonic()
        event: dict[str, Any] = {
            "execution_id": state["execution_id"],
            "change_id": state["change_id"],
            "node": name,
            "started_at": started_at,
        }
        try:
            update = await node(state)
        except BaseException as exc:
            event |= {"outcome": "error", "error": f"{type(exc).__name__}: {exc}"[:1_000]}
            event["duration_ms"] = round((time.monotonic() - started) * 1000)
            await _safe(observer, event)
            raise
        event |= {
            "outcome": "ok",
            "duration_ms": round((time.monotonic() - started) * 1000),
            "summary": summarize(update),
        }
        await _safe(observer, event)
        return update

    return run


async def _safe(observer: NodeObserver, event: dict[str, Any]) -> None:
    try:
        await observer.record(event)
    except Exception:  # the timeline is diagnostics: never break the workflow
        import logging

        logging.getLogger(__name__).exception("Could not record node event")
