from pathlib import Path
from typing import Literal, Self

from pydantic import Field, HttpUrl, SecretStr, model_validator

from common.settings import BaseServiceSettings


class OrchestratorSettings(BaseServiceSettings):
    service_name: str = "orchestrator"
    mongodb_uri: SecretStr
    mongodb_database: str = "ri_business"
    postgres_dsn: SecretStr
    rabbitmq_url: SecretStr

    # Topology is always declared; consumption only starts when explicitly enabled (ADR 0008).
    workflow_consumer_enabled: bool = False
    consumer_prefetch: int = Field(default=1, ge=1, le=16)
    delivery_limit: int = Field(default=5, ge=1, le=20)
    message_max_attempts: int = Field(default=3, ge=1, le=10)
    message_retry_delay_seconds: float = Field(default=10, ge=0, le=600)
    node_timeout_seconds: float = Field(default=120, gt=0, le=1_800)
    node_max_attempts: int = Field(default=3, ge=1, le=5)

    # Browser service (Phase 4). Unset: investigations are unavailable -> PENDING_REVIEW.
    browser_url: HttpUrl | None = None
    # Above the browser's own INVESTIGATION_TIMEOUT_SECONDS (180 by default).
    browser_timeout_seconds: float = Field(default=240, gt=0, le=1_800)
    # Documents service (Phase 5). Unset: screenings are unavailable -> PENDING_REVIEW.
    documents_url: HttpUrl | None = None
    documents_timeout_seconds: float = Field(default=180, gt=0, le=1_800)

    # Investigated content (browser artifacts, read-only) for the final reassessment (ADR 0017).
    artifacts_dir: Path | None = None
    max_evidence_chars: int = Field(default=6_000, ge=500, le=50_000)

    # "mcp" is reserved for the MongoDB MCP adapter (pending the real server's contract).
    knowledge_provider: Literal["static", "mcp"] = "static"
    knowledge_static_path: Path | None = None

    @model_validator(mode="after")
    def _knowledge_config(self) -> Self:
        if not self.workflow_consumer_enabled:
            return self
        if self.knowledge_provider == "mcp":
            raise ValueError("KNOWLEDGE_PROVIDER=mcp is not implemented yet (ADR 0007)")
        if self.knowledge_static_path is None:
            raise ValueError("KNOWLEDGE_STATIC_PATH is required with KNOWLEDGE_PROVIDER=static")
        return self
