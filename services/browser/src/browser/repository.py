"""`investigations` (owner: browser, ADR 0003): full investigation record for traceability."""

from datetime import UTC, datetime
from typing import Any

from pymongo import ASCENDING
from pymongo.asynchronous.database import AsyncDatabase

from contracts.investigation import InvestigationRequest, InvestigationResponse

INVESTIGATIONS = "investigations"


class InvestigationStore:
    def __init__(self, db: AsyncDatabase[dict[str, Any]]) -> None:
        self._investigations = db[INVESTIGATIONS]

    async def ensure_indexes(self) -> None:
        await self._investigations.create_index([("change_id", ASCENDING)])
        await self._investigations.create_index([("execution_id", ASCENDING)])

    async def save(
        self,
        request: InvestigationRequest,
        response: InvestigationResponse,
        mcp_calls: list[dict[str, Any]],
    ) -> None:
        """One record per investigation run (a resumed execution may investigate twice)."""
        await self._investigations.insert_one(
            {
                "_id": response.investigation_id,
                "execution_id": request.execution_id,
                "change_id": request.change_id,
                "account_id": request.account_id,
                "correlation_id": request.correlation_id,
                "request": request.model_dump(mode="json"),
                "response": response.model_dump(mode="json"),
                "mcp_calls": mcp_calls,
                "created_at": datetime.now(UTC),
            }
        )
