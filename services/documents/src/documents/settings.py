from pathlib import Path

from pydantic import Field, SecretStr

from common.settings import BaseServiceSettings


class DocumentsSettings(BaseServiceSettings):
    service_name: str = "documents"
    mongodb_uri: SecretStr
    mongodb_database: str = "ri_business"
    artifacts_dir: Path

    max_document_bytes: int = Field(default=25 * 1024 * 1024, ge=1024, le=500 * 1024 * 1024)
    max_pages: int = Field(default=500, ge=1, le=5_000)
    download_timeout_seconds: float = Field(default=60, gt=0, le=600)
    # Comma-separated hosts allowed to resolve to private IPs (e.g. the test fixture site).
    allowed_private_hosts: str = ""

    chunk_chars: int = Field(default=6_000, ge=500, le=50_000)
    max_chunks: int = Field(default=8, ge=1, le=50)
    # LLM screening (needs LLM_*). Disabled: documents are downloaded/extracted, then FAILED.
    llm_screening_enabled: bool = False

    @property
    def allowed_private_host_set(self) -> frozenset[str]:
        return frozenset(h.strip() for h in self.allowed_private_hosts.split(",") if h.strip())
