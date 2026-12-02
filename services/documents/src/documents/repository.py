"""MongoDB persistence (owner: documents): `documents`, `screenings`, `document_changes`."""

from datetime import UTC, datetime
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

from contracts.screening import ScreeningRequest, ScreeningResponse

DOCUMENTS = "documents"
SCREENINGS = "screenings"
DOCUMENT_CHANGES = "document_changes"


class DocumentRepository:
    def __init__(self, db: AsyncDatabase[dict[str, Any]]) -> None:
        self._db = db

    async def save_document(
        self, sha256: str, url: str, storage_ref: str, page_count: int, metadata: dict[str, str]
    ) -> None:
        """One record per content hash; every URL that served it is kept."""
        now = datetime.now(UTC)
        await self._db[DOCUMENTS].update_one(
            {"_id": sha256},
            {
                "$set": {
                    "storage_ref": storage_ref,
                    "page_count": page_count,
                    "metadata": metadata,
                },
                "$addToSet": {"urls": url},
                "$setOnInsert": {"first_seen_at": now},
                "$currentDate": {"last_seen_at": True},
            },
            upsert=True,
        )

    async def find_screening(self, screening_id: str) -> ScreeningResponse | None:
        doc = await self._db[SCREENINGS].find_one({"_id": screening_id})
        return ScreeningResponse.model_validate(doc["result"]) if doc else None

    async def save_screening(self, screening_id: str, result: ScreeningResponse) -> None:
        await self._db[SCREENINGS].replace_one(
            {"_id": screening_id},
            {"result": result.model_dump(mode="json"), "created_at": datetime.now(UTC)},
            upsert=True,
        )

    async def link(self, request: ScreeningRequest, sha256: str, screening_id: str | None) -> None:
        """Document <-> originating change, idempotent per execution and document."""
        await self._db[DOCUMENT_CHANGES].replace_one(
            {"_id": f"{request.execution_id}:{sha256}"},
            {
                "execution_id": request.execution_id,
                "change_id": request.change_id,
                "account_id": request.account_id,
                "correlation_id": request.correlation_id,
                "document_url": str(request.document_url),
                "document_sha256": sha256,
                "screening_id": screening_id,
                "updated_at": datetime.now(UTC),
            },
            upsert=True,
        )
