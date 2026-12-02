"""PageCrawl check -> DetectedChange. Pure functions: no I/O, no classification."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4, uuid5

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from contracts import CHANGE_NORMALIZED, ChangeNormalizedV1, EventEnvelope
from ingestion.pagecrawl import PageCrawlCheck, PageCrawlPage

# Fixed namespace so change_id is stable across restarts and replicas (idempotency key).
CHANGE_NAMESPACE = UUID("6c0a3d5e-2f4b-4b8e-9a61-7d3c2e1f0b9a")

BASELINE_STATUS = "initial"


class DetectedChange(BaseModel):
    """Business record stored in `changes` (owner: ingestion)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    change_id: UUID
    account_id: str = Field(min_length=1)
    source_url: HttpUrl
    page_name: str | None
    country: str | None = None
    detected_at: datetime
    ingested_at: datetime
    summary: str | None
    diff: str | None
    diff_truncated: bool
    pagecrawl_page_id: int
    pagecrawl_check_id: int
    pagecrawl_status: str
    pagecrawl_priority_score: str | None
    # Everything else PageCrawl knows about the change (ADR 0016).
    pagecrawl_details: dict[str, Any] | None = None


def to_event(change: DetectedChange) -> EventEnvelope[ChangeNormalizedV1]:
    """correlation_id = change_id, so every service's logs for this change correlate."""
    return EventEnvelope[ChangeNormalizedV1](
        event_type=CHANGE_NORMALIZED,
        event_version=1,
        execution_id=str(uuid4()),
        correlation_id=str(change.change_id),
        account_id=change.account_id,
        payload=ChangeNormalizedV1(
            change_id=change.change_id,
            source_url=change.source_url,
            detected_at=change.detected_at,
            pagecrawl_page_id=change.pagecrawl_page_id,
            pagecrawl_check_id=change.pagecrawl_check_id,
            pagecrawl_status=change.pagecrawl_status,
        ),
    )


def change_id_for(account_id: str, page_id: int, check_id: int) -> UUID:
    return uuid5(CHANGE_NAMESPACE, f"{account_id}:{page_id}:{check_id}")


def is_change(check: PageCrawlCheck) -> bool:
    """`initial` is the page's first capture, not a change. Everything else goes downstream."""
    return check.status != BASELINE_STATUS


def normalize(
    account_id: str,
    page: PageCrawlPage,
    check: PageCrawlCheck,
    diff: str | None,
    *,
    max_diff_chars: int,
    now: datetime | None = None,
    details: dict[str, Any] | None = None,
) -> DetectedChange:
    truncated = diff is not None and len(diff) > max_diff_chars
    return DetectedChange(
        change_id=change_id_for(account_id, page.id, check.id),
        account_id=account_id,
        source_url=HttpUrl(page.url),
        page_name=page.name,
        detected_at=check.created_at,
        ingested_at=now or datetime.now(UTC),
        summary=check.ai_summary,
        diff=diff[:max_diff_chars] if diff is not None else None,
        diff_truncated=truncated,
        pagecrawl_page_id=page.id,
        pagecrawl_check_id=check.id,
        pagecrawl_status=check.status,
        pagecrawl_priority_score=check.priority_score,
        pagecrawl_details=details,
    )
