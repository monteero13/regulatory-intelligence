from pathlib import Path

from pydantic import Field, SecretStr, model_validator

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
    # Bounded agent over the regulatory-pdf MCP server when the fast path cannot decide
    # (ADR 0013). Requires LLM screening and a tool-calling model.
    pdf_agent_enabled: bool = False
    pdf_mcp_url: str = "http://pdf-mcp:8000/mcp"
    pdf_agent_max_tool_calls: int = Field(default=8, ge=1, le=20)
    pdf_agent_timeout_seconds: float = Field(default=120, gt=0, le=600)
    # Characters of each tool result fed back to the model. Keep
    # max_tool_calls x this well below the model's context (e.g. 1500 for an 8K local model).
    pdf_agent_max_result_chars: int = Field(default=6_000, ge=500, le=20_000)
    browser_user_agent: str | None = None

    @model_validator(mode="after")
    def _agent_needs_llm(self) -> "DocumentsSettings":
        if self.pdf_agent_enabled and not self.llm_screening_enabled:
            raise ValueError("PDF_AGENT_ENABLED requires LLM_SCREENING_ENABLED")
        return self

    @property
    def allowed_private_host_set(self) -> frozenset[str]:
        return frozenset(h.strip() for h in self.allowed_private_hosts.split(",") if h.strip())
