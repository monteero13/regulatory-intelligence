from typing import Final
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from contracts.events import UtcDatetime

CHANGE_NORMALIZED: Final = "change.normalized"


class ChangeNormalizedV1(BaseModel):
    """Payload of `change.normalized` v1. References only: the full change lives in `changes`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    change_id: UUID
    source_url: HttpUrl
    detected_at: UtcDatetime
    pagecrawl_page_id: int = Field(ge=1)
    pagecrawl_check_id: int = Field(ge=1)
    pagecrawl_status: str = Field(min_length=1)
