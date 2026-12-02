"""MongoDB adapters: read `changes` (owner: ingestion, read-only here) and write `assessments`."""

from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from orchestrator.domain import ChangeInput

CHANGES = "changes"
ASSESSMENTS = "assessments"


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


class MongoAssessmentStore:
    """One assessment per execution; replace by _id keeps retries and resumes idempotent."""

    def __init__(self, db: AsyncDatabase[dict[str, Any]]) -> None:
        self._assessments = db[ASSESSMENTS]

    async def save(self, assessment: dict[str, Any]) -> None:
        await self._assessments.replace_one({"_id": assessment["_id"]}, assessment, upsert=True)
