from fastapi.testclient import TestClient
from pydantic import SecretStr

from orchestrator.main import build_app
from orchestrator.settings import OrchestratorSettings


def test_health() -> None:
    settings = OrchestratorSettings(
        environment="test",
        mongodb_uri=SecretStr("mongodb://unused"),
        postgres_dsn=SecretStr("postgresql://unused"),
        rabbitmq_url=SecretStr("amqp://unused"),
    )
    response = TestClient(build_app(settings)).get("/health")
    assert response.status_code == 200
    assert response.json()["service"] == "orchestrator"
