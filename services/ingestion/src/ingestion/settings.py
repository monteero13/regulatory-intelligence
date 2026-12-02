from pathlib import Path

from pydantic import Field, HttpUrl, SecretStr

from common.settings import BaseServiceSettings


class IngestionSettings(BaseServiceSettings):
    service_name: str = "ingestion"
    mongodb_uri: SecretStr
    mongodb_database: str = "ri_business"
    rabbitmq_url: SecretStr
    # Artifact storage for PageCrawl images (ADR 0016); unset -> changes stored without details.
    artifacts_dir: Path | None = None

    pagecrawl_base_url: HttpUrl
    pagecrawl_token_encryption_key: SecretStr
    pagecrawl_timeout_seconds: float = Field(default=30, gt=0, le=300)
    pagecrawl_max_retries: int = Field(default=3, ge=0, le=10)
    pagecrawl_max_retry_after_seconds: float = Field(default=120, gt=0, le=3600)
    pagecrawl_history_take: int = Field(default=20, ge=1, le=200)

    poll_interval_seconds: float = Field(default=300, ge=10)
    max_diff_chars: int = Field(default=100_000, ge=1_000, le=5_000_000)
    outbox_interval_seconds: float = Field(default=5, gt=0)
    outbox_batch_size: int = Field(default=100, ge=1, le=1_000)
