import asyncio

from fastapi.testclient import TestClient

from common.app import CORRELATION_HEADER, create_app
from common.settings import BaseServiceSettings


def _settings() -> BaseServiceSettings:
    return BaseServiceSettings(
        service_name="demo", environment="test", readiness_timeout_seconds=0.1
    )


async def _ok() -> None:
    return None


async def _broken() -> None:
    raise ConnectionError("db down at 10.0.0.5")


async def _hangs() -> None:
    await asyncio.sleep(10)


def test_health() -> None:
    client = TestClient(create_app(_settings(), {"db": _broken}))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "demo"}


def test_ready_when_all_checks_pass() -> None:
    client = TestClient(create_app(_settings(), {"db": _ok}))
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"db": "ok"}}


def test_not_ready_when_a_check_fails_without_leaking_details() -> None:
    client = TestClient(create_app(_settings(), {"db": _broken, "mq": _ok}))
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["checks"] == {"db": "fail", "mq": "ok"}
    assert "10.0.0.5" not in response.text


def test_not_ready_when_a_check_times_out() -> None:
    client = TestClient(create_app(_settings(), {"db": _hangs}))
    assert client.get("/ready").status_code == 503


def test_correlation_id_propagated() -> None:
    client = TestClient(create_app(_settings()))
    response = client.get("/health", headers={CORRELATION_HEADER: "corr-123"})
    assert response.headers[CORRELATION_HEADER] == "corr-123"


def test_correlation_id_generated_when_missing() -> None:
    client = TestClient(create_app(_settings()))
    assert client.get("/health").headers[CORRELATION_HEADER]


def test_metrics_endpoint_exposes_http_metrics_by_route_template() -> None:
    client = TestClient(create_app(_settings()))
    client.get("/health")
    body = client.get("/metrics").text
    assert 'ri_http_requests_total{method="GET",route="/health",status="200"}' in body
    assert "ri_http_request_duration_seconds_bucket" in body
