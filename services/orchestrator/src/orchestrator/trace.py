"""End-to-end trace of one change across services (read-only, ADR 0011).

Each collection keeps its single writer (ADR 0003); this module only reads them.
"""

from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from orchestrator.state import execution_id_for

MAX_ITEMS = 50


async def build_trace(db: AsyncDatabase[dict[str, Any]], change_id: str) -> dict[str, Any] | None:
    execution_id = execution_id_for(change_id)
    change = await db["changes"].find_one({"_id": change_id}, {"diff": 0})
    execution = await db["executions"].find_one({"_id": execution_id})
    assessment = await db["assessments"].find_one({"_id": execution_id})
    if change is None and execution is None and assessment is None:
        return None

    events = await (
        db["outbox"]
        .find({"correlation_id": change_id}, {"body": 0})
        .sort("created_at", 1)
        .to_list(MAX_ITEMS)
    )
    investigations = await (
        db["investigations"]
        .find({"change_id": change_id}, {"request": 0, "response.extracted.excerpt": 0})
        .sort("created_at", 1)
        .to_list(MAX_ITEMS)
    )
    links = await db["document_changes"].find({"change_id": change_id}).to_list(MAX_ITEMS)
    screening_ids = [link["screening_id"] for link in links if link.get("screening_id")]
    screenings = await db["screenings"].find({"_id": {"$in": screening_ids}}).to_list(MAX_ITEMS)

    by_id = {s["_id"]: s["result"] for s in screenings}
    nodes = await (
        db["node_events"]
        .find({"execution_id": execution_id}, {"_id": 0})
        .sort("started_at", 1)
        .to_list(200)
    )
    llm_calls = await (
        db["llm_interactions"]
        .find({"change_id": change_id})
        .sort("created_at", 1)
        .to_list(MAX_ITEMS * 2)
    )
    records = [change, execution, assessment, *investigations, *links]
    return {
        "change_id": change_id,
        "execution_id": execution_id,
        "correlation_ids": sorted(
            {r["correlation_id"] for r in records if r and "correlation_id" in r}
        ),
        "change": change,
        "events": events,
        "execution": execution,
        "assessment": assessment,
        "investigations": investigations,
        "nodes": nodes,
        "llm_interactions": llm_calls,
        "documents": [link | {"screening": by_id.get(link.get("screening_id"))} for link in links],
    }


async def list_changes(db: AsyncDatabase[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Most recent changes with their final assessment and the latest run's node band."""
    changes = await (
        db["changes"]
        .find({}, {"diff": 0, "pagecrawl_details": 0})
        .sort("detected_at", -1)
        .to_list(limit)
    )
    ids = {execution_id_for(c["_id"]): c["_id"] for c in changes}
    assessments = {
        a["_id"]: a
        async for a in db["assessments"].find(
            {"_id": {"$in": list(ids)}}, {"final_result": 1, "updated_at": 1}
        )
    }
    events: dict[str, list[dict[str, Any]]] = {}
    async for event in (
        db["node_events"]
        .find(
            {"execution_id": {"$in": list(ids)}},
            {"_id": 0, "execution_id": 1, "node": 1, "outcome": 1, "duration_ms": 1},
        )
        .sort("started_at", 1)
    ):
        events.setdefault(event.pop("execution_id"), []).append(event)
    return [
        _list_item(change, execution_id, assessments.get(execution_id), events.get(execution_id))
        for execution_id, change in ((execution_id_for(c["_id"]), c) for c in changes)
    ]


def latest_run(events: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Node events of the last run only: a reprocessed change starts again at load_change."""
    events = events or []
    starts = [i for i, e in enumerate(events) if e.get("node") == "load_change"]
    return events[starts[-1] :] if starts else events


def _list_item(
    change: dict[str, Any],
    execution_id: str,
    assessment: dict[str, Any] | None,
    events: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    final = (assessment or {}).get("final_result") or {}
    classification = final.get("classification") or {}
    return {
        "change_id": change["_id"],
        "execution_id": execution_id,
        "account_id": change.get("account_id"),
        "page_name": change.get("page_name"),
        "source_url": change.get("source_url"),
        "detected_at": change.get("detected_at"),
        "summary": change.get("summary"),
        "status": final.get("status"),
        "reason": final.get("reason"),
        "confidence": classification.get("confidence"),
        "assessed_at": (assessment or {}).get("updated_at"),
        "band": latest_run(events),
    }
