from fastapi.testclient import TestClient
from pydantic import SecretStr

from ingestion.main import build_app
from ingestion.settings import IngestionSettings


def test_health() -> None:
    settings = IngestionSettings(
        environment="test",
        mongodb_uri=SecretStr("mongodb://unused"),
        rabbitmq_url=SecretStr("amqp://unused"),
    )
    response = TestClient(build_app(settings)).get("/health")
    assert response.status_code == 200
    assert response.json()["service"] == "ingestion"
