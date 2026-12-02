"""`changes` + `outbox` persistence (owner: ingestion). One transaction per change (ADR 0006)."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pymongo import ASCENDING, AsyncMongoClient
from pymongo.errors import DuplicateKeyError

from contracts import ChangeNormalizedV1, EventEnvelope
from ingestion.normalize import DetectedChange

CHANGES = "changes"
OUTBOX = "outbox"


class ChangeRepository:
    def __init__(self, client: AsyncMongoClient[dict[str, Any]], database: str) -> None:
        self._client = client
        self._db = client[database]

    async def ensure_indexes(self) -> None:
        await self._db[OUTBOX].create_index(
            [("published_at", ASCENDING), ("created_at", ASCENDING)]
        )
        await self._db[CHANGES].create_index(
            [
                ("account_id", ASCENDING),
                ("pagecrawl_page_id", ASCENDING),
                ("pagecrawl_check_id", ASCENDING),
            ],
            unique=True,
        )

    async def exists(self, change_id: UUID) -> bool:
        return await self._db[CHANGES].count_documents({"_id": str(change_id)}, limit=1) == 1

    async def save_with_event(
        self, change: DetectedChange, event: EventEnvelope[ChangeNormalizedV1]
    ) -> bool:
        """Store the change and its outbox event atomically. False if the change already exists."""
        change_doc = change.model_dump(exclude={"change_id"}) | {
            "_id": str(change.change_id),
            "source_url": str(change.source_url),
        }
        outbox_doc = {
            "_id": str(event.event_id),
            "event_type": event.event_type,
            "correlation_id": event.correlation_id,
            "body": event.model_dump_json(),
            "created_at": datetime.now(UTC),
            "published_at": None,
        }
        async with self._client.start_session() as session:
            try:
                async with await session.start_transaction():
                    await self._db[CHANGES].insert_one(change_doc, session=session)
                    await self._db[OUTBOX].insert_one(outbox_doc, session=session)
            except DuplicateKeyError:
                return False
        return True
