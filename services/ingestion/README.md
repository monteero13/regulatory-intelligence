# ingestion

PageCrawl polling, change normalization and event publishing (Phase 1). Must not implement regulatory classification.

Phase 0 status: health/readiness skeleton only.

## Configuration

| Variable | Required | Description |
|---|---|---|
| `ENVIRONMENT` | yes | `dev` \| `test` \| `prod` |
| `LOG_LEVEL` | no | default `INFO` |
| `MONGODB_URI` | yes | business database (`ri_business`) |
| `RABBITMQ_URL` | yes | event broker |

## Endpoints

- `GET /health` — liveness.
- `GET /ready` — MongoDB and RabbitMQ reachable.

## Commands

```bash
uv run pytest services/ingestion
uv run --package ingestion uvicorn ingestion.main:build_app --factory --reload   # needs env vars
docker build -f services/ingestion/Dockerfile -t ri-ingestion .
docker compose up ingestion
```
