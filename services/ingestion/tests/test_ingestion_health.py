from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import HttpUrl, SecretStr

from ingestion.main import build_app
from ingestion.settings import IngestionSettings


def test_health() -> None:
    settings = IngestionSettings(
        environment="test",
        mongodb_uri=SecretStr("mongodb://unused"),
        rabbitmq_url=SecretStr("amqp://unused"),
        pagecrawl_base_url=HttpUrl("https://pagecrawl.test"),
        pagecrawl_token_encryption_key=SecretStr(Fernet.generate_key().decode()),
    )
    # No `with`: lifespan (workers, connections) does not start.
    response = TestClient(build_app(settings)).get("/health")
    assert response.status_code == 200
    assert response.json()["service"] == "ingestion"
