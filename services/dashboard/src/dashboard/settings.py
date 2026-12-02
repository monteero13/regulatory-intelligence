from pathlib import Path

from pydantic import SecretStr

from common.settings import BaseServiceSettings


class DashboardSettings(BaseServiceSettings):
    """Read-only monitoring UI (ADR 0014). Every source is optional at runtime: a missing one
    is shown as unavailable instead of breaking the page."""

    service_name: str = "dashboard"
    mongodb_uri: SecretStr
    mongodb_database: str = "ri_business"
    artifacts_dir: Path
    orchestrator_url: str = "http://orchestrator:8000"
    prometheus_url: str = "http://prometheus:9090"
    rabbitmq_management_url: str = "http://rabbitmq:15672"
    rabbitmq_user: str
    rabbitmq_password: SecretStr
    # name=url pairs, comma-separated: health/readiness probed on each.
    service_urls: str = (
        "ingestion=http://ingestion:8000,orchestrator=http://orchestrator:8000,"
        "browser=http://browser:8000,documents=http://documents:8000"
    )
    pdf_mcp_url: str = "http://pdf-mcp:8000"
    refresh_seconds: int = 15

    @property
    def services(self) -> dict[str, str]:
        pairs = (item.split("=", 1) for item in self.service_urls.split(",") if "=" in item)
        return {name.strip(): url.strip() for name, url in pairs}
