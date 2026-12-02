"""Dashboard data layer: HTTP sources parsed and failures returned as values."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from dashboard.data import Sources, Unavailable
from dashboard.settings import DashboardSettings
from pydantic import SecretStr
from pymongo import MongoClient

from common.storage import ArtifactStore

Handler = Callable[[httpx.Request], httpx.Response]


def _sources(tmp_path: Path, handler: Handler) -> Sources:
    settings = DashboardSettings(
        environment="test",
        mongodb_uri=SecretStr("mongodb://127.0.0.1:1/?serverSelectionTimeoutMS=100"),
        artifacts_dir=tmp_path,
        rabbitmq_user="u",
        rabbitmq_password=SecretStr("p"),
        service_urls="orchestrator=http://orchestrator:8000",
    )
    mongo: MongoClient[dict[str, Any]] = MongoClient(
        settings.mongodb_uri.get_secret_value(), connect=False
    )
    return Sources(settings, mongo, httpx.Client(transport=httpx.MockTransport(handler)))


def test_queues_from_rabbitmq_management_api(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"].startswith("Basic ")
        return httpx.Response(
            200,
            json=[
                {
                    "name": "orchestrator.change.normalized",
                    "messages_ready": 3,
                    "messages_unacknowledged": 1,
                    "consumers": 1,
                    "type": "quorum",
                },
                {
                    "name": "orchestrator.change.normalized.dlq",
                    "messages_ready": 2,
                    "consumers": 0,
                    "type": "quorum",
                },
            ],
        )

    queues = _sources(tmp_path, handle).queues()
    assert isinstance(queues, list)
    assert queues[0]["ready"] == 3 and not queues[0]["dead_letter"]
    assert queues[1]["dead_letter"] and queues[1]["ready"] == 2


def test_alert_rules_from_prometheus(tmp_path: Path) -> None:
    rules = {
        "data": {
            "groups": [
                {
                    "rules": [
                        {
                            "type": "alerting",
                            "name": "ServiceDown",
                            "state": "firing",
                            "labels": {"severity": "critical"},
                            "annotations": {"summary": "browser is not reachable"},
                            "alerts": [{}],
                        },
                        {"type": "recording", "name": "ignored"},
                    ]
                }
            ]
        }
    }
    alerts = _sources(tmp_path, lambda _: httpx.Response(200, json=rules)).alerts()
    assert alerts == [
        {
            "alert": "ServiceDown",
            "state": "firing",
            "severity": "critical",
            "active": 1,
            "summary": "browser is not reachable",
        }
    ]


def test_prometheus_range_is_flattened_into_series(tmp_path: Path) -> None:
    body = {
        "data": {
            "result": [
                {
                    "metric": {"outcome": "COMPLETED", "instance": "x"},
                    "values": [[1_800_000_000, "1.5"], [1_800_000_060, "2"]],
                }
            ]
        }
    }
    rows = _sources(tmp_path, lambda _: httpx.Response(200, json=body)).prom_range("q", 60)
    assert isinstance(rows, list)
    assert [r["value"] for r in rows] == [1.5, 2.0]
    assert rows[0]["series"] == "outcome=COMPLETED"


def test_unreachable_sources_become_values_not_exceptions(tmp_path: Path) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    src = _sources(tmp_path, down)
    assert isinstance(src.queues(), Unavailable)
    assert isinstance(src.alerts(), Unavailable)
    assert isinstance(src.prom_query("up"), Unavailable)
    assert isinstance(src.trace("x"), Unavailable)
    health = src.services_health()
    assert {h["service"] for h in health} == {"orchestrator", "pdf-mcp", "prometheus", "rabbitmq"}
    assert not any(h["ok"] for h in health)


def test_readiness_details_are_shown(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ready":
            return httpx.Response(
                503, json={"status": "unavailable", "checks": {"mongodb": "fail"}}
            )
        return httpx.Response(200, json={})

    health = _sources(tmp_path, handle).services_health()
    orchestrator = next(h for h in health if h["service"] == "orchestrator")
    assert orchestrator == {
        "service": "orchestrator",
        "ok": False,
        "status": "503",
        "detail": "mongodb=fail",
    }


def test_trace_unknown_change_is_none(tmp_path: Path) -> None:
    assert _sources(tmp_path, lambda _: httpx.Response(404)).trace("missing") is None


def test_artifacts_are_read_safely(tmp_path: Path) -> None:
    ref = ArtifactStore(tmp_path).put("screenshots", "e1", "s.png", b"\x89PNG")
    src = _sources(tmp_path, lambda _: httpx.Response(200))
    assert src.artifact(ref) == b"\x89PNG"
    assert src.artifact("artifact://../../etc/passwd") is None
    assert src.artifact("artifact://screenshots/e1/missing.png") is None
