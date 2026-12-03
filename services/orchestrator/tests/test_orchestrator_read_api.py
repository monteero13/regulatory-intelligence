from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr

from common.storage import ArtifactStore
from orchestrator.main import build_app
from orchestrator.settings import OrchestratorSettings
from orchestrator.trace import latest_run


def _client(artifacts: Path) -> TestClient:
    settings = OrchestratorSettings(
        environment="test",
        mongodb_uri=SecretStr("mongodb://unused"),
        postgres_dsn=SecretStr("postgresql://unused"),
        rabbitmq_url=SecretStr("amqp://unused"),
        artifacts_dir=artifacts,
    )
    return TestClient(build_app(settings))


def test_artifacts_are_served_and_text_is_never_html(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    page = store.put("extracted", "e1", "step-2.html", b"<script>alert(1)</script>")
    image = store.put("screenshots", "e1", "s.png", b"\x89PNG")
    client = _client(tmp_path)
    text = client.get("/v1/artifacts", params={"ref": page})
    assert text.headers["content-type"].startswith("text/plain")
    assert text.headers["x-content-type-options"] == "nosniff"
    assert client.get("/v1/artifacts", params={"ref": image}).headers["content-type"] == "image/png"


def test_artifact_paths_cannot_escape_storage(tmp_path: Path) -> None:
    client = _client(tmp_path / "store")
    (tmp_path / "secret.txt").write_text("x")
    for ref in ("artifact://../secret.txt", "/etc/passwd", "artifact://missing/a/b"):
        assert client.get("/v1/artifacts", params={"ref": ref}).status_code == 404


def test_latest_run_keeps_only_the_last_execution_of_a_reprocessed_change() -> None:
    events = [{"node": n} for n in ("load_change", "classify", "load_change", "persist")]
    assert [e["node"] for e in latest_run(events)] == ["load_change", "persist"]
    assert latest_run(None) == []
