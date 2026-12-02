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
