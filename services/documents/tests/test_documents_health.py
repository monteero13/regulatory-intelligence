from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr

from documents.main import build_app
from documents.settings import DocumentsSettings


def test_health(tmp_path: Path) -> None:
    settings = DocumentsSettings(
        environment="test", mongodb_uri=SecretStr("mongodb://unused"), artifacts_dir=tmp_path
    )
    response = TestClient(build_app(settings)).get("/health")
    assert response.status_code == 200
    assert response.json()["service"] == "documents"
