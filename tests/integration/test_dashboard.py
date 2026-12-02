"""Every dashboard page renders against the running stack (Streamlit AppTest).

Run: docker compose --profile test up -d --build
     uv run --env-file .env pytest -m integration tests/integration/test_dashboard.py -v
"""

import os
from pathlib import Path

import pytest
from pymongo import MongoClient
from streamlit.testing.v1 import AppTest

pytestmark = pytest.mark.integration

PAGES = [
    "overview",
    "executions",
    "llm",
    "ingestion",
    "browser",
    "documents",
    "metrics",
    "operations",
]


@pytest.fixture(autouse=True)
def _local_endpoints(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name, value in {
        "MONGODB_URI": "mongodb://localhost:27017/?directConnection=true",
        "ARTIFACTS_DIR": str(tmp_path),
        "ORCHESTRATOR_URL": "http://localhost:8002",
        "PROMETHEUS_URL": "http://localhost:9090",
        "RABBITMQ_MANAGEMENT_URL": "http://localhost:15672",
        "SERVICE_URLS": "ingestion=http://localhost:8001,orchestrator=http://localhost:8002,"
        "browser=http://localhost:8003,documents=http://localhost:8004",
        "PDF_MCP_URL": "http://localhost:8005",
        "RABBITMQ_USER": os.environ["RABBITMQ_USER"],
        "RABBITMQ_PASSWORD": os.environ["RABBITMQ_PASSWORD"],
    }.items():
        monkeypatch.setenv(name, value)


def _page(name: str, query: str = "") -> AppTest:
    script = f"{query}\nfrom dashboard import pages\npages.{name}()\n"
    return AppTest.from_string(script, default_timeout=60).run()


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_without_errors(page: str) -> None:
    app = _page(page)
    assert not app.exception, app.exception
    assert app.title, "page title missing"


def test_overview_shows_live_metrics_and_tables() -> None:
    app = _page("overview")
    assert {"Cambios", "Evaluaciones"} <= {m.label for m in app.metric}
    assert app.dataframe


def test_trace_page_renders_a_real_change() -> None:
    client: MongoClient[dict[str, object]] = MongoClient(
        "mongodb://localhost:27017/?directConnection=true"
    )
    doc = client["ri_business"]["assessments"].find_one({}, {"change_id": 1})
    client.close()
    if doc is None:
        pytest.skip("no assessments yet in the dev stack")
    query = f"import streamlit as st\nst.query_params['change_id'] = '{doc['change_id']}'"
    app = _page("trace", query)
    assert not app.exception, app.exception
    assert app.header and app.expander
