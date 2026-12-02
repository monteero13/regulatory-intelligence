import socket
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import HttpUrl, SecretStr

from browser.main import build_app
from browser.settings import BrowserSettings


def _closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _client(tmp_path: Path) -> TestClient:
    settings = BrowserSettings(
        environment="test",
        artifacts_dir=tmp_path,
        mongodb_uri=SecretStr("mongodb://127.0.0.1:1/?serverSelectionTimeoutMS=200"),
        playwright_mcp_url=HttpUrl(f"http://127.0.0.1:{_closed_port()}/mcp"),
    )
    return TestClient(build_app(settings))


def test_health(tmp_path: Path) -> None:
    assert _client(tmp_path).get("/health").json()["service"] == "browser"


def test_ready_fails_when_playwright_mcp_unreachable(tmp_path: Path) -> None:
    response = _client(tmp_path).get("/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["playwright_mcp"] == "fail"


def test_investigation_request_is_validated(tmp_path: Path) -> None:
    response = _client(tmp_path).post("/v1/investigations", json={"source_url": "not-a-url"})
    assert response.status_code == 422


def test_unreachable_playwright_mcp_is_503(tmp_path: Path) -> None:
    response = _client(tmp_path).post(
        "/v1/investigations",
        json={
            "execution_id": "e1",
            "correlation_id": "c1",
            "change_id": "chg1",
            "account_id": "ana",
            "source_url": "https://www.example.gov/x",
        },
    )
    assert response.status_code == 503
