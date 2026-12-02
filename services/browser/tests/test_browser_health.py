from pathlib import Path

from fastapi.testclient import TestClient

from browser.main import build_app
from browser.settings import BrowserSettings


def test_health_and_ready(tmp_path: Path) -> None:
    client = TestClient(build_app(BrowserSettings(environment="test", artifacts_dir=tmp_path)))
    assert client.get("/health").json()["service"] == "browser"
    assert client.get("/ready").status_code == 200
