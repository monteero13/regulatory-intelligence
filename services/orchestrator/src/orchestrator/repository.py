"""MongoDB adapters: read `changes` (owner: ingestion, read-only here) and write `assessments`."""

from pathlib import Path
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from common.storage import ArtifactStore
from orchestrator.domain import ChangeInput
from orchestrator.state import execution_id_for

CHANGES = "changes"
ASSESSMENTS = "assessments"
EXECUTIONS = "executions"
NODE_EVENTS = "node_events"
MAX_ATTEMPTS_KEPT = 50


class MongoChangeReader:
    def __init__(self, db: AsyncDatabase[dict[str, Any]]) -> None:
        self._changes = db[CHANGES]

    async def load(self, change_id: str) -> ChangeInput | None:
        doc = await self._changes.find_one(
            {"_id": change_id},
            {"source_url": 1, "summary": 1, "diff": 1, "diff_truncated": 1},
        )
        if doc is None:
            return None
        return ChangeInput(
            change_id=doc["_id"],
            source_url=doc["source_url"],
            summary=doc.get("summary"),
            diff=doc.get("diff"),
            diff_truncated=doc.get("diff_truncated", False),
        )


class MongoExecutionHistory:
    """`executions` (owner: orchestrator): one document per execution, bounded attempt list."""

    def __init__(self, db: AsyncDatabase[dict[str, Any]]) -> None:
        self._executions = db[EXECUTIONS]

    async def record_attempt(self, attempt: dict[str, Any]) -> None:
        execution_id = execution_id_for(str(attempt["change_id"]))
        await self._executions.update_one(
            {"_id": execution_id},
            {
                "$setOnInsert": {
                    "change_id": attempt["change_id"],
                    "account_id": attempt["account_id"],
                    "correlation_id": attempt["correlation_id"],
                    "first_attempt_at": attempt["started_at"],
                },
                "$set": {
                    "last_outcome": attempt["outcome"],
                    "last_error": attempt.get("error"),
                    "last_attempt_at": attempt["started_at"],
                },
                "$inc": {"attempt_count": 1},
                "$push": {"attempts": {"$each": [attempt], "$slice": -MAX_ATTEMPTS_KEPT}},
            },
            upsert=True,
        )


class ArtifactEvidenceReader:
    """Reads investigated text by artifact reference (browser output, read-only mount)."""

    def __init__(self, root: Path) -> None:
        self._store = ArtifactStore(root)

    def read_text(self, ref: str) -> str | None:
        try:
            return self._store.get(ref).decode(errors="replace")
        except (ValueError, OSError):
            return None


class MongoNodeEvents:
    """`node_events` (owner: orchestrator): per-node timeline of each execution (ADR 0015)."""

    def __init__(self, db: AsyncDatabase[dict[str, Any]]) -> None:
        self._events = db[NODE_EVENTS]

    async def record(self, event: dict[str, Any]) -> None:
        await self._events.insert_one(dict(event))


class MongoAssessmentStore:
    """One assessment per execution; replace by _id keeps retries and resumes idempotent."""

    def __init__(self, db: AsyncDatabase[dict[str, Any]]) -> None:
        self._assessments = db[ASSESSMENTS]

    async def save(self, assessment: dict[str, Any]) -> None:
        await self._assessments.replace_one({"_id": assessment["_id"]}, assessment, upsert=True)
