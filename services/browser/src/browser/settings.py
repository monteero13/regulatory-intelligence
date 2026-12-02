from pathlib import Path

from pydantic import Field, HttpUrl, SecretStr

from common.settings import BaseServiceSettings


class BrowserSettings(BaseServiceSettings):
    service_name: str = "browser"
    artifacts_dir: Path
    mongodb_uri: SecretStr
    mongodb_database: str = "ri_business"
    playwright_mcp_url: HttpUrl
    mcp_call_timeout_seconds: float = Field(default=30, gt=0, le=120)
    investigation_timeout_seconds: float = Field(default=180, gt=0, le=900)
    max_actions_per_page: int = Field(default=3, ge=1, le=10)
    # LLM fallback when no candidate matches the changed text (needs LLM_*).
    llm_selection_enabled: bool = False
