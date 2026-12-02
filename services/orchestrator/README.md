# orchestrator

LangGraph regulatory workflow (Phase 3), MongoDB MCP knowledge adapter (Phase 2). Calls `browser` and `documents` over versioned HTTP (ADR 0002). Must not implement browser automation.

Phase 0 status: health/readiness skeleton only. `graphs/`, `nodes/`, `state/`, `prompts/`, `adapters/` are created when Phase 2–3 need them.

## Configuration

| Variable | Required | Description |
|---|---|---|
| `ENVIRONMENT` | yes | `dev` \| `test` \| `prod` |
| `LOG_LEVEL` | no | default `INFO` |
| `MONGODB_URI` | yes | business database (`ri_business`) |
| `POSTGRES_DSN` | yes | LangGraph checkpoints |
| `RABBITMQ_URL` | yes | event broker |

## Endpoints

- `GET /health` — liveness.
- `GET /ready` — MongoDB, PostgreSQL and RabbitMQ reachable.

## Commands

```bash
uv run pytest services/orchestrator
uv run --package orchestrator uvicorn orchestrator.main:build_app --factory --reload   # needs env vars
docker build -f services/orchestrator/Dockerfile -t ri-orchestrator .
docker compose up orchestrator
```
