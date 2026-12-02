# dashboard

Read-only monitoring UI (Streamlit) for the whole platform: http://localhost:8501. Decisions: [ADR 0014](../../docs/decisions/0014-monitoring-dashboard.md).

| Module | Responsibility |
|---|---|
| `data.py` | read-only access: MongoDB, trace API, Prometheus, RabbitMQ management, readiness probes, artifacts |
| `pages.py` | the pages (overview, evaluations, trace with per-node flow and LLM prompts/responses, LLM, ingestion, browser, documents, metrics, alerts & queues) |
| `app.py` | navigation; `python -m dashboard` starts the server |

## Configuration

| Variable | Required | Default |
|---|---|---|
| `MONGODB_URI` / `MONGODB_DATABASE` | yes / no | / `ri_business` |
| `ARTIFACTS_DIR` | yes | mounted read-only |
| `RABBITMQ_USER` / `RABBITMQ_PASSWORD` | yes | management API |
| `ORCHESTRATOR_URL`, `PROMETHEUS_URL`, `RABBITMQ_MANAGEMENT_URL`, `SERVICE_URLS`, `PDF_MCP_URL` | no | Compose service names |
| `REFRESH_SECONDS` | no | 15 |

No authentication: bound to 127.0.0.1 only.

## Commands

```bash
uv run pytest services/dashboard
uv run --env-file .env pytest -m integration tests/integration/test_dashboard.py -v
docker compose up -d --build dashboard
```
