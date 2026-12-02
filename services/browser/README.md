# browser

Playwright MCP investigation of ambiguous changes: modal, diagram and dedicated page (Phase 4). Stores screenshots in artifact storage and returns references. Must not implement document extraction.

Phase 0 status: health/readiness skeleton only. No RabbitMQ: the orchestrator calls it over versioned HTTP (ADR 0002).

## Configuration

| Variable | Required | Description |
|---|---|---|
| `ENVIRONMENT` | yes | `dev` \| `test` \| `prod` |
| `LOG_LEVEL` | no | default `INFO` |
| `ARTIFACTS_DIR` | yes | writable artifact storage (Docker volume in dev) |

## Endpoints

- `GET /health` — liveness.
- `GET /ready` — artifact directory writable.

## Commands

```bash
uv run pytest services/browser
ENVIRONMENT=dev ARTIFACTS_DIR=./artifacts uv run --package browser uvicorn browser.main:build_app --factory --reload
docker build -f services/browser/Dockerfile -t ri-browser .
docker compose up browser
```
